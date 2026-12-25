"""Lengths of time between two moments."""
from datetime import datetime, timedelta


def minutes(start, end):
    """Whole minutes from start to end, rounded down. Both are ISO 8601 texts with a UTC offset."""
    a, b = (datetime.fromisoformat(t) for t in (start, end))
    if b < a:
        raise ValueError("end is before start")
    return (b - a) // timedelta(minutes=1)
