"""Find people with too much planned work."""


def overloaded(plan, limit):
    """Unfinished: adds up the hours, but does not check for negative values yet."""
    totals = {}
    for name, _day, hours in plan:
        totals[name] = totals.get(name, 0) + hours
    return sorted(name for name, total in totals.items() if total > limit)
