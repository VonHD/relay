"""Lengths of time between two moments."""
from datetime import datetime


def minutes(start, end):
    """Whole minutes from start to end, rounded down. Both are ISO 8601 texts with a UTC offset."""
    a, b = (datetime.fromisoformat(t).replace(tzinfo=None) for t in (start, end))
    if b < a:
        raise ValueError("end is before start")
    return int((b - a).total_seconds() // 60)
