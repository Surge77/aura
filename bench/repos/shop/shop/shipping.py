"""What delivery costs."""

FREE_FROM = 500
COST = 40


def delivery(total):
    """Free from 500 on, 40 below that."""
    return 0 if total > FREE_FROM else COST
