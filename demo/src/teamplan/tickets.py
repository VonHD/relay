"""Summarize synthetic tickets."""


def count_open(tickets):
    """Count open tickets without mutating the input."""
    return sum(ticket["state"] == "open" for ticket in tickets)


def overdue(tickets, today):
    """Ids of open tickets due today or earlier, earliest due date first, then by id."""
    late = [t for t in tickets if t["state"] == "open" and t["due"] <= today]
    return [t["id"] for t in sorted(late, key=lambda t: (t["due"], t["id"]))]
