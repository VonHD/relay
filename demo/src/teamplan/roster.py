"""Who is on the team."""


def drop_inactive(members):
    """Remove every inactive member from the list in place and return it.

    Each member is a dict with a "name" and an "active" flag.
    """
    for member in members:
        if not member["active"]:
            members.remove(member)
    return members
