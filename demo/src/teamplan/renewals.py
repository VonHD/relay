"""Charge dates, reminders and totals of subscriptions."""
from bisect import bisect_right
from calendar import monthrange
from datetime import date, datetime, timedelta

STEP = {"day": 1, "week": 7}


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _is_date(d):
    return isinstance(d, date) and not isinstance(d, datetime)


def _check(sub):
    _need(type(sub["every"]) is int and sub["every"] >= 1, "every must be a whole number of 1 or more")
    _need(sub["unit"] in ("day", "week", "month", "year"), "unknown unit")
    ends, paused = sub.get("ends"), sub.get("paused") or []
    _need(_is_date(sub["start"]) and (ends is None or _is_date(ends)), "not a date")
    _need(ends is None or ends >= sub["start"], "ends before start")
    for a, b in paused:
        _need(_is_date(a) and _is_date(b) and a <= b, "bad pause")


def _between(sub, first, until):
    """Charge dates from first to until, without walking through the time before first."""
    _check(sub)
    _need(_is_date(first) and isinstance(until, date), "not a date")
    start, last = sub["start"], min(until, sub.get("ends") or until)
    first, out = max(first, start), []
    if last < first:
        return out
    if sub["unit"] in STEP:
        step = STEP[sub["unit"]] * sub["every"]
        lo, hi = start.toordinal() + -((start - first).days // step) * step, last.toordinal()
        out = [date.fromordinal(n) for n in range(lo, hi + 1, step)]
    else:
        step = sub["every"] * (12 if sub["unit"] == "year" else 1)
        zero = start.year * 12 + start.month - 1
        n = max(0, (first.year * 12 + first.month - 1 - zero) // step)
        while (zero + n * step) <= last.year * 12 + last.month - 1:
            y, m = divmod(zero + n * step, 12)
            d = date(y, m + 1, min(28 if sub["unit"] == "year" and m == 1 else start.day, monthrange(y, m + 1)[1]))
            if first <= d <= last:
                out.append(d)
            n += 1
    paused = sub.get("paused") or []
    return [d for d in out if not any(a <= d < b for a, b in paused)]


def dates(sub, until):
    _check(sub)
    return _between(sub, sub["start"], until)


def _unique(subs):
    ids = [s["id"] for s in subs]
    _need(len(set(ids)) == len(ids), "two subscriptions with the same id")


def reminders(subs, sent, today, days_before=3):
    _unique(subs)
    until = today + timedelta(days=min(days_before, (date.max - today).days))
    found = [(s["id"], d) for s in subs for d in _between(s, today, until) if (s["id"], d) not in sent]
    return sorted(found, key=lambda pair: (pair[1], pair[0]))


def total(subs, first, last):
    _unique(subs)
    out = {}
    for s in subs:
        prices, cents = sorted(s.get("prices") or [], key=lambda p: p[0]), 0
        for d in _between(s, first, last):
            n = sum(p[0] < d for p in prices)
            _need(n, f"no price for {s['id']} on {d}")
            cents += prices[n - 1][1]
        out[s["id"]] = cents
    return out
