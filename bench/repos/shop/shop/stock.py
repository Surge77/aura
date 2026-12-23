"""What is on the shelves: a dictionary of names and amounts."""


class OutOfStock(Exception):
    pass


def take(stock, name, amount):
    """Takes an amount off the shelf."""
    if stock.get(name, 0) < amount:
        raise OutOfStock(name)
    stock[name] -= amount


def running_low(stock, limit=5):
    return sorted(name for name, amount in stock.items() if amount < limit)
