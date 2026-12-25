import time

import pytest

from teamplan.rota import chart, late, plan


def task(name, days=1, skill="x", **more):
    return {"name": name, "days": days, "skill": skill, **more}


def person(name, *away, skills=("x",)):
    return {"name": name, "skills": list(skills), "away": [list(p) for p in away]}


def rows(result):
    return [(r["task"], r["person"], r["start"], r["end"]) for r in result]


def test_due_order_on_a_day_but_result_ties_in_given_order():
    tasks = [task("A"), task("B", due=5), task("C", due=0)]
    assert rows(plan(tasks, [person("P"), person("Q")])) == [
        ("B", "Q", 0, 0), ("C", "P", 0, 0), ("A", "P", 1, 1)]


def test_fewest_days_of_work_wins():
    tasks = [task("A", 2), task("B", 2), task("C", 1, after=["A"])]
    people = [person("P"), person("Q", skills=["x", "y"])]
    assert rows(plan(tasks + [task("D", 1, "y")], people))[-2:] == [("C", "P", 2, 2), ("D", "Q", 2, 2)]


def test_task_must_fit_between_absences():
    assert rows(plan([task("A", 3)], [person("P", [1, 2], [4, 6])])) == [("A", "P", 7, 9)]


def test_long_absence_is_fast():
    began = time.perf_counter()
    result = plan([task("A", 2)], [person("P", [0, 1000000000])])
    assert time.perf_counter() - began < 1
    assert rows(result) == [("A", "P", 1000000001, 1000000002)]


def test_long_chain():
    tasks = [task(str(i), after=[str(i - 1)] if i else []) for i in range(1500)]
    assert plan(tasks[::-1], [person("P")])[-1]["end"] == 1499


@pytest.mark.parametrize("tasks, people", [
    ([task("A"), task("A")], [person("P")]),
    ([], [person("P"), person("P")]),
    *[([task("A", days)], [person("P")]) for days in (0, -1, 1.0, "1", None, True)],
    *[([task("A", due=due)], [person("P")]) for due in (-1, 1.0, "1", True, False)],
    *[([], [{"name": "P", "skills": [], "away": [pair]}])
      for pair in ([2, 1], [-1, 1], [0], [0, 1, 2], [0, 1.0], [False, 1], [0, True], 3)],
    ([task("A", after=["Z"])], [person("P")]),
    ([task("A", after=["A"])], [person("P")]),
    ([task("A", after=["B"]), task("B", after=["A"]), task("C")], [person("P")]),
    ([task("A", skill="y")], [person("P")]),
    ([task("A")], []),
])
def test_bad_input(tasks, people):
    with pytest.raises(ValueError):
        plan(tasks, people)


def test_nothing_to_do():
    assert plan([], []) == []
    assert late([], []) == []


def test_late_order():
    tasks = [task("A", due=0), task("B", due=2), task("C"), task("D", 9, due=0)]
    result = [{"task": n, "person": "P", "start": 0, "end": e} for n, e in [("D", 8), ("C", 9), ("B", 2), ("A", 1)]]
    assert late(result, tasks) == [("D", 8), ("A", 1)]


def test_chart():
    people = [person("Al", [1, 1000000000]), person("Beth", [7, 9], [0, 0], [0, 1])]
    result = [{"task": "One", "person": "Al", "start": 0, "end": 0},
              {"task": "Two", "person": "Beth", "start": 2, "end": 3}]
    assert chart(result, people) == "Al   O---\nBeth --TT"
    assert chart([], people) == "Al\nBeth"
    assert chart([], []) == chart(result, []) == ""
