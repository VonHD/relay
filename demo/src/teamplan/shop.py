"""Rules of the shop, as decided in the log."""


def shipping_fee(total):
    return 0 if total >= 4000 else 490


def points(total):
    return total // 100


def can_cancel(status, hours):
    return status in ("paid", "hold") and hours <= 24


def invoice_lines(lines):
    return sorted(lines, key=lambda line: line["position"])


def price_after(total, codes):
    percent = max(codes, default=0)
    return total - total * percent // 100


def card_text(digits, business):
    shown = 4 if business else 2
    return "*" * (len(digits) - shown) + digits[-shown:]


def tax(prices):
    return sum(prices) * 19 // 100


def may_change(moves_day, changes_box):
    return not (moves_day and changes_box)
