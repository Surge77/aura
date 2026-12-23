from shop.shipping import delivery


def test_small_orders_pay_for_delivery():
    assert delivery(499) == 40


def test_free_delivery():
    assert delivery(500) == 0
