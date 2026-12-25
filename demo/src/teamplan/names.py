def same_name(a: str, b: str) -> bool:
    """Compare names without regard to case or surrounding whitespace. Spaces inside a name still count."""
    return a.strip().casefold() == b.strip().casefold()
