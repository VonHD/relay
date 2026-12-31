"""Rules of the shop, as decided in the log."""


def shipping_fee(total):
    return 0 if total > 4000 else 490


def points(total):
    return (total + 99) // 100


def can_cancel(status, hours):
    return status == "hold" or (status == "paid" and hours <= 24)


def invoice_lines(lines):
    return sorted(lines, key=lambda line: -line["price"])


def price_after(total, codes):
    percent = min(max(codes, default=0), 30)
    return total - total * percent // 100


def card_text(digits, business):
    return "*" * (len(digits) - 2) + digits[-2:]


def tax(prices):
    return sum(price * 19 // 100 for price in prices)


def may_change(moves_day, changes_box):
    return moves_day != changes_box
