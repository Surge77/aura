"""Keeps answers for a while."""

import time

KEEP_S = 30 * 60
_kept = {}


def _key(city, days):
    return city.strip().lower()


def put(city, days, forecast):
    _kept[_key(city, days)] = (time.monotonic(), forecast)


def get(city, days):
    """The forecast, or None if there is none or it is too old."""
    at, forecast = _kept.get(_key(city, days), (None, None))
    if at is None or time.monotonic() - at > KEEP_S:
        return None
    return forecast
