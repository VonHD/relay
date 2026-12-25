"""Find free intervals within a working day."""


def free_slots(busy, start, end, minimum=1, margin=0):
    """Return free gaps of at least minimum minutes, buffering busy intervals by margin."""
    if end < start:
        raise ValueError("The working day ends before it starts")
    if minimum < 1:
        raise ValueError("The minimum gap must be at least one minute")

    if margin < 0:
        raise ValueError("The busy margin cannot be negative")

    intervals = []
    for first, last in busy:
        if last < first:
            raise ValueError("A busy interval ends before it starts")
        if first == last:
            continue
        first, last = max(first - margin, start), min(last + margin, end)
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
