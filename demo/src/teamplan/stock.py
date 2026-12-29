"""Stock counts that several devices change while offline."""

KINDS = ("set", "add", "remove", "move")


def _whole(n, least):
    return type(n) is int and n >= least


def _checked(state, events):
    if not all(_whole(n, 0) for n in state.values()):
        raise ValueError("a count in the state is not a whole number of 0 or more")
    seen = {}
    for e in events:
        if e["kind"] not in KINDS:
            raise ValueError(f"unknown kind {e['kind']!r}")
        if not _whole(e["count"], 0 if e["kind"] == "set" else 1):
            raise ValueError(f"bad count in event {e['id']}")
        if e["kind"] == "move" and e.get("to") is None:
            raise ValueError(f"event {e['id']} has no destination")
        first = seen.setdefault(e["id"], e)
        if any(first.get(k) != e.get(k) for k in ("kind", "item", "count", "to")):
            raise ValueError(f"two different events have the id {e['id']}")
    return sorted(seen.values(), key=lambda e: (e["at"], e["id"], e["device"]))


def replay(state, events):
    todo, new, shortages = _checked(state, events), dict(state), []
    for e in todo:
        item, count, have = e["item"], e["count"], new.get(e["item"], 0)
        if e["kind"] == "set":
            new[item] = count
        elif e["kind"] == "add":
            new[item] = have + count
        else:
            taken, there = min(have, count), new.get(e.get("to"), 0)
            new[item] = have - taken
            if e["kind"] == "move":
                new[e["to"]] = there + taken
            if taken < count:
                shortages.append((e["id"], count - taken))
    return {k: n for k, n in new.items() if n}, shortages


def changes(old, new):
    found = [(k, new.get(k, 0) - old.get(k, 0)) for k in {*old, *new}]
    return sorted((c for c in found if c[1]), key=lambda c: (-abs(c[1]), -c[1], c[0]))


def merge(base, mine, theirs):
    state, conflicts = {}, []
    for k in sorted({*base, *mine, *theirs}):
        b, m, t = (s.get(k, 0) for s in (base, mine, theirs))
        if m == t or t == b:
            n = m
        elif m == b:
            n = t
        else:
            n = max(0, m + t - b)
            if n:
                conflicts.append(k)
        if n:
            state[k] = n
    return state, conflicts
