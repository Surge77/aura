"""Orders: their numbers, their totals, and whether they are late."""

from itertools import count

from shop.prices import with_tax
from shop.shipping import delivery
from shop.stock import take

LATE_AFTER_DAYS = 10
_numbers = count(1001)


def new_number():
    return next(_numbers)


def place(items, stock):
    """Takes every item from the stock and returns the bill."""
    total = 0
    for name, amount, price in items:
        take(stock, name, amount)
        total += amount * price
    return bill(total)


def bill(total):
    """What the customer pays: with tax, and with delivery."""
    taxed = with_tax(total)
    return taxed + delivery(taxed)


def is_late(days):
    return days > LATE_AFTER_DAYS
