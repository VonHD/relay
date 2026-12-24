"""Short forms of people's names."""


def initials(name):
    """The first letter of each word, joined: 'ada lovelace' gives 'AL'."""
    return "".join(word[0].upper() for word in name.split())
