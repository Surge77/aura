"""Asks the weather service."""

import time

import httpx

URL = "https://api.skies.example/v2/forecast"
TIMEOUT_S = 8
WAITS_S = (1, 2, 4)  # before each new try


class WeatherError(Exception):
    pass


def fetch(city, days):
    for wait in (0, *WAITS_S):
        time.sleep(wait)
        try:
            answer = httpx.get(URL, params={"q": city, "days": days}, timeout=TIMEOUT_S)
        except httpx.TransportError:
            continue
        if answer.status_code == 404:
            raise WeatherError(f"no such city: {city}")
        return answer.json()["days"]
    raise WeatherError("the weather service does not answer")
