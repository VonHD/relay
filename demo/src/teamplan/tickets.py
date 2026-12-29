"""Summarize synthetic tickets."""


def count_open(tickets):
    """Count open tickets without mutating the input."""
    return sum(ticket["state"] == "open" for ticket in tickets)


def overdue(tickets, today):
    """Ids of open tickets due today or earlier, earliest due date first, then by id."""
    late = [t for t in tickets if t["state"] == "open" and t["due"] <= today]
    return [t["id"] for t in sorted(late, key=lambda t: (t["due"], t["id"]))]


def summary(tickets, today):
    """One line for a phone: full counts, and at most two overdue ids."""
    late = overdue(tickets, today)
    text = f"{count_open(tickets)} open, "
    if not late:
        return text + "none overdue"
    more = f" (+{len(late) - 2} more)" if len(late) > 2 else ""
    return text + f"{len(late)} overdue: {', '.join(late[:2])}{more}"
