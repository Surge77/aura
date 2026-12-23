from weather import cache


def test_kept():
    cache.put("Pune", 3, ["sun"])
    assert cache.get("pune ", 3) == ["sun"]


def test_unknown():
    assert cache.get("Oslo", 3) is None
