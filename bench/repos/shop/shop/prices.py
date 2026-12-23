"""What things cost."""

TAX = 0.18


def with_tax(price):
    """The price with tax, to two decimals."""
    return round(price * (1 + TAX), 2)
