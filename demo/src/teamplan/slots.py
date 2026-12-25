"""Find free intervals within a working day."""


def free_slots(busy, start, end, minimum=1):
    """Return free gaps of at least minimum minutes within [start, end)."""
    if end < start:
        raise ValueError("The working day ends before it starts")
    if minimum < 1:
        raise ValueError("The minimum gap must be at least one minute")

    intervals = []
    for first, last in busy:
        if last < first:
            raise ValueError("A busy interval ends before it starts")
        first, last = max(first, start), min(last, end)
        if first < last:
            intervals.append((first, last))

    gaps = []
    cursor = start
    for first, last in sorted(intervals):
        if first - cursor >= minimum:
            gaps.append((cursor, first))
        cursor = max(cursor, last)
    if end - cursor >= minimum:
        gaps.append((cursor, end))
    return gaps
