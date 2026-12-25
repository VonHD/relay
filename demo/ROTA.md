Add `demo/src/teamplan/rota.py`, using only the Python standard library, with three functions. Days are whole numbers counted from 0.

**plan(tasks, people)** decides who does what, and when.

- A task is a dict: `name`, `days` (a whole number, 1 or more), `skill`, and optionally `after` (a list of task names) and `due` (a day number, 0 or more, or None).
- A person is a dict: `name`, `skills` (a list), and optionally `away` (a list of `[first, last]` pairs of days, both included). Pairs may overlap and come in any order.
- Go through the days in order from day 0. On each day, look at the tasks that have not started and whose `after` tasks have all ended on an earlier day. Take them in this order: smallest `due` first, tasks without a `due` last, ties in the order given.
- For each of those tasks, the people who can take it are those who have the skill, are not on another task that day, and are not away on any day from the start of the task to its end. Choose the one with the fewest days of work given so far, ties in the order given. If nobody can take it that day, leave it for a later day and go on to the next task.
- A task runs without a break: started on day `s`, it ends on day `s + days - 1`. The person is free again the day after.
- Return a list of dicts with `task`, `person`, `start` and `end`, sorted by `start`, ties in the order the tasks were given.
- Raise `ValueError` for: two tasks or two people with the same name; `days` that is not a whole number of 1 or more; `due` that is not None or a whole number of 0 or more; an `away` pair that is not two whole numbers with 0 <= first <= last; an `after` name that is not a task; tasks that wait on each other in a circle, or on themselves; a skill that nobody has. `True` and `False` are not whole numbers.
- Do not change the arguments. A long absence must not make it slow: planning around an `away` pair of `[0, 1000000000]` takes well under a second.

**late(result, tasks)** returns a list of `(name, days_late)` for tasks that end after their `due`, most days late first, ties in the order the tasks were given. `result` is what `plan` returned.

**chart(result, people)** returns text with one line per person, in the order given, joined by newlines, with no newline at the end.

- Each line is the name, padded with spaces on the right to the longest name, then one space, then one character for each day from 0 to the last `end` in `result`.
- The character is the first character of the task's name on days the person works, `-` on days they are away, and `.` otherwise.
- If `result` is empty, each line is only the name, without padding or a trailing space. If there are no people, return an empty string.
