import pytest

from shop.orders import bill, is_late, place
from shop.stock import OutOfStock


def test_place_takes_from_the_stock():
    stock = {"assam": 3}
    place([("assam", 2, 100)], stock)
    assert stock == {"assam": 1}


def test_not_enough():
    with pytest.raises(OutOfStock):
        place([("assam", 4, 100)], {"assam": 3})


def test_bill():
    assert bill(1000) == 1180


def test_late():
    assert is_late(11)
    assert not is_late(10)
