"""Summarize synthetic tickets."""


def count_open(tickets):
    """Count open tickets without mutating the input."""
    return sum(ticket["state"] == "open" for ticket in tickets)
