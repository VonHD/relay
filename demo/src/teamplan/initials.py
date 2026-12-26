def initials(name):
    """Return uppercase initials of whitespace-separated words."""
    words = name.split()
    if not words:
        raise ValueError("Expected at least one word")
    return "".join(word[0].upper() for word in words)
