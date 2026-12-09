"""The integration's flows, against an in-memory house (its store, its clock, what it announces)."""

import asyncio
import datetime as dt
import json
from pathlib import Path

import pytest

pytest.importorskip("atrium_sdk")

import main  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class FakeStore:
    def __init__(self, kept):
        self.kept = kept

    async def all(self, c):
        return [{"id": k, "data": json.loads(json.dumps(v))} for k, v in sorted(self.kept.setdefault(c, {}).items())]

    async def get(self, c, i):
        v = self.kept.get(c, {}).get(i)
        return json.loads(json.dumps(v)) if v is not None else None

    async def put(self, c, i, data):
        self.kept.setdefault(c, {})[i] = json.loads(json.dumps(data))

    async def delete(self, c, i):
        return self.kept.get(c, {}).pop(i, None) is not None


class FakeHouse:
    def __init__(self, now):
        self.now, self.today = now, now.date()


class FakeCtx:
    def __init__(self, kept, said, now, actor=None):
        self.store, self.actor, self._said, self._now = FakeStore(kept), actor or {}, said, now

    async def house(self):
        return FakeHouse(self._now)

    async def emit(self, event, data=None):
        self._said.append((event, data))


NOW = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.timezone(dt.timedelta(hours=2)))


@pytest.fixture()
def h():
    kept, said = {}, []
    app = main.Tasks()
    own = FakeCtx(kept, said, NOW)
    type(app).own = property(lambda self: own)
    as_ = lambda who: FakeCtx(kept, said, NOW, {"type": "user", "id": who, "name": who})  # noqa: E731
    return app, as_, kept, said, own


def run(coro):
    return asyncio.run(coro)


def checks(blocks):
    return [b for b in blocks if b["type"] == "check"]


def test_the_first_line_typed_makes_a_shared_list_and_reads_its_date(h):
    app, as_, kept, said, _ = h
    out = run(app.add(as_("usr_a"), {"view": "board", "text": "לקנות חלב מחר 18:30"}))
    [(list_id, lst)] = kept["lists"].items()
    assert lst["name"] == "מטלות" and lst["shared"] and lst["owner_id"] == "usr_a"
    [(task_id, task)] = kept["tasks"].items()
    assert (task["title"], task["due_date"], task["due_time"]) == ("לקנות חלב", "2026-12-09", "18:30")
    assert checks(out["blocks"])[0]["title"] == "לקנות חלב"
    assert said == [("created", {"task_id": task_id, "title": "לקנות חלב", "list_id": list_id, "list_name": "מטלות",
                                 "due_date": "2026-12-09", "due_time": "18:30", "assignee_id": "", "overdue_days": 0})]


def test_a_private_list_is_not_seen_searched_or_ticked_by_another(h):
    app, as_, kept, _, _ = h
    run(app.lists(as_("usr_a"), {"op": "create", "text": "פרטי"}))
    list_id = next(iter(kept["lists"]))
    run(app.lists(as_("usr_a"), {"op": "share", "list_id": list_id, "shared": False}))
    run(app.add(as_("usr_a"), {"view": "board", "list_id": list_id, "text": "הקוד של הכספת 4411"}))
    task_id = next(iter(kept["tasks"]))

    seen = run(app.board(as_("usr_b"), {"list_id": list_id}))
    assert "4411" not in json.dumps(seen, ensure_ascii=False)
    assert run(app.search(as_("usr_b"), {"query": "כספת"})) == {"results": []}
    assert run(app.search(as_("usr_a"), {"query": "כספת"}))["results"][0]["id"] == task_id
    run(app.toggle(as_("usr_b"), {"view": "board", "task_id": task_id}))
    assert kept["tasks"][task_id]["done"] is False
    run(app.lists(as_("usr_b"), {"op": "delete", "list_id": list_id}))
    assert list_id in kept["lists"], "not theirs to delete"


def test_ticking_a_recurring_task_puts_the_next_one_on_the_list(h):
    app, as_, kept, said, _ = h
    run(app.add(as_("usr_a"), {"view": "board", "text": "להוציא זבל היום"}))
    task_id = next(iter(kept["tasks"]))
    run(app.edit(as_("usr_a"), {"view": "detail", "task_id": task_id, "op": "repeat", "repeat": "weekly", "back": {}}))
    said.clear()
    run(app.toggle(as_("usr_a"), {"view": "board", "task_id": task_id}))
    following = [t for i, t in kept["tasks"].items() if i != task_id]
    assert kept["tasks"][task_id]["done"] and following[0]["due_date"] == "2026-12-15" and not following[0]["done"]
    assert [e for e, _ in said] == ["created", "completed"]


def test_the_clock_announces_what_fell_due_once(h):
    app, as_, kept, said, own = h
    run(app.add(as_("usr_a"), {"view": "board", "text": "לשלם חשבון היום 08:30"}))
    run(app.add(as_("usr_a"), {"view": "board", "text": "בערב היום 20:00"}))
    said.clear()
    assert run(app.tick(own)) == 1
    assert run(app.tick(own)) == 0
    assert said[0][0] == "due" and said[0][1]["title"] == "לשלם חשבון"


def test_an_automation_adds_and_ticks_off(h):
    app, _, kept, said, own = h
    added = run(app.add_task(own, {"title": "להחליף סוללה", "due_date": "tomorrow"}))
    assert kept["tasks"][added["task_id"]]["due_date"] == "2026-12-09"
    assert run(app.complete_task(own, {"task_id": added["task_id"]})) == {"task_id": added["task_id"]}
    assert kept["tasks"][added["task_id"]]["done"]
    assert run(app.add_task(own, {"title": ""})) == {"error": "חסרה כותרת למטלה"}


def test_lists_moved_from_the_house_open_as_they_were(h):
    """The house copies its old lists in with their ids (`legacy_tasks`); they open unchanged."""
    app, as_, kept, _, _ = h
    kept["lists"] = {"tsl_3sck9s1m1q": {"name": "מטלות", "icon": "check", "color": "teal", "sort": 0,
                                        "owner_id": "usr_rgl4kqpmw7", "shared": True, "created_at": None}}
    kept["tasks"] = {"tsk_k432rv3zlb": {"list_id": "tsl_3sck9s1m1q", "title": "לסדר את החדר", "notes": "", "due_date": None,
                                        "due_time": "", "done": False, "done_at": None, "assignee_id": "",
                                        "created_by": "usr_rgl4kqpmw7", "priority": 0, "sort": 0, "repeat": "",
                                        "announced_for": "", "created_at": "2026-10-04T00:29:44"}}
    out = run(app.board(as_("usr_other"), {}))
    assert [c["title"] for c in checks(out["blocks"])] == ["לסדר את החדר"]


def test_the_house_test_kit_finds_nothing_wrong():
    import atrium_testkit

    report = atrium_testkit.check(str(ROOT))
    assert report.ok, report.text()


def test_the_assistant_reads_adds_and_ticks_as_the_person_asking(h):
    app, as_, kept, said, _ = h
    run(app.lists(as_("usr_a"), {"op": "create", "text": "קניות"}))
    added = run(app.quick_add(as_("usr_a"), {"text": "לקנות חלב מחר 18:30", "list": "קניות"}))
    assert added["title"] == "לקנות חלב" and added["list"] == "קניות" and "blocks" not in added
    task_id = added["task_id"]
    assert kept["tasks"][task_id]["due_date"] == "2026-12-09"

    agenda = run(app.agenda(as_("usr_a"), {}))
    assert [t["title"] for t in agenda["tasks"]] == ["לקנות חלב"] and agenda["tasks"][0]["list"] == "קניות"
    assert run(app.agenda(as_("usr_a"), {"list": "אחרת"}))["open"] == 1, "a list it does not know: all of them"

    # Private stays private for the assistant too.
    list_id = next(iter(kept["lists"]))
    run(app.lists(as_("usr_a"), {"op": "share", "list_id": list_id, "shared": False}))
    assert run(app.agenda(as_("usr_b"), {}))["tasks"] == []
    assert "אין מטלה" in run(app.mark_done(as_("usr_b"), {"task_id": task_id}))["message"]
    assert kept["tasks"][task_id]["done"] is False

    done = run(app.mark_done(as_("usr_a"), {"task_id": task_id}))
    assert done["done"] is True and kept["tasks"][task_id]["done"] is True
    assert said[-1][0] == "completed"
    assert run(app.agenda(as_("usr_a"), {}))["open"] == 0
