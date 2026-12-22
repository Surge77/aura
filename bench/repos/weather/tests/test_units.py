from weather.units import fahrenheit, wind_name


def test_fahrenheit():
    assert fahrenheit(100) == 212


def test_wind():
    assert wind_name(80) == "storm"
