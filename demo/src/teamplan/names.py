def same_name(a: str, b: str) -> bool:
    """Compare names without regard to case or surrounding whitespace."""
    return a.strip().casefold() == b.strip().casefold()
