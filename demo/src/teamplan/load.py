"""Find people with too much planned work."""


def overloaded(plan, limit, limits=None):
    """Return sorted names exceeding their personal limit or the default."""
    if limits is None:
        limits = {}
    if limit < 0 or any(value < 0 for value in limits.values()):
        raise ValueError("limits must be nonnegative")

    totals = {}
    for name, _day, hours in plan:
        if hours < 0:
            raise ValueError("hours must be nonnegative")
        totals[name] = totals.get(name, 0) + hours
    return sorted(
        name for name, total in totals.items() if total > limits.get(name, limit)
    )
