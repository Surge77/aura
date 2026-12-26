from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from jarvis.online import OnlineError
from jarvis.tools.base import ToolError
from jarvis.tools.weather import Weather

FRANCE = {
    "name": "Paris",
    "admin1": "Île-de-France",
    "country": "France",
    "country_code": "FR",
    "latitude": 48.85,
    "longitude": 2.35,
}
TEXAS = {
    "name": "Paris",
    "admin1": "Texas",
    "country": "United States",
    "country_code": "US",
    "latitude": 33.66,
    "longitude": -95.56,
}
START = datetime(2026, 12, 25)  # it is the 26th there, but not yet for the service


def forecast() -> dict[str, Any]:
    hours = [START + timedelta(hours=n) for n in range(72)]
    days = [START + timedelta(days=n) for n in range(8)]
    return {
        "current": {
            "time": "2026-12-26T00:15",
            "interval": 900,
            "temperature_2m": 21.4,
            "apparent_temperature": 22.6,
            "relative_humidity_2m": 67,
            "weather_code": 3,
            "wind_speed_10m": 5.7,
        },
        "hourly": {
            "time": [f"{at:%Y-%m-%dT%H:%M}" for at in hours],
            "temperature_2m": [float(at.hour) for at in hours],
            "precipitation_probability": [None if at.hour == 3 else at.hour for at in hours],
            "weather_code": [61] * 72,
        },
        "daily": {
            "time": [f"{day:%Y-%m-%d}" for day in days],
            "weather_code": [95, 0, 1, 2, 3, 45, 4, 99],
            "temperature_2m_min": [float(n) for n in range(8)],
            "temperature_2m_max": [20.0 + n for n in range(8)],
            "precipitation_probability_max": [10 * n for n in range(8)],
            "sunrise": [f"{day:%Y-%m-%d}T07:04" for day in days],
            "sunset": [f"{day:%Y-%m-%d}T18:05" for day in days],
        },
    }


class OpenMeteo:
    def __init__(self, *places: Any, sky: Any = None) -> None:
        self.places, self.sky = places, sky or forecast()
        self.asked: list[Mapping[str, list[str]]] = []

    def __call__(
        self, url: str, body: Mapping[str, Any] | None = None, headers: Mapping[str, str] = {}
    ) -> Any:
        parts = urlsplit(url)
        self.asked.append(parse_qs(parts.query))
        if parts.hostname == "geocoding-api.open-meteo.com":
            return {"results": list(self.places)} if self.places else {}
        assert parts.hostname == "api.open-meteo.com"
        return self.sky


async def test_now_the_next_hours_and_the_week() -> None:
    told, service = list[str](), OpenMeteo(FRANCE, TEXAS)
    result = await Weather(told.append, fetch=service).run({"place": " paris "})
    lines = result.output.splitlines()
    assert lines[:4] == [
        "Weather in Paris, Île-de-France, France",
        "Now, 00:15 on Saturday there: 21 °C, feels like 23, overcast, humidity 67%, wind 6 km/h",
        "03:00: 3 °C, light rain, rain unknown",
        "06:00: 6 °C, light rain, rain 6%",
    ]
    assert lines[9].startswith("00:00: ")
    assert lines[10] == ("paris, today, Saturday: 1 to 21 °C, clear, rain 10%, sun 07:04 to 18:05")
    assert lines[11].startswith("paris, tomorrow, Sunday: 2 to 22 °C, mostly clear")
    assert lines[15].startswith("paris, Thursday: 6 to 26 °C, mixed weather")
    assert lines[-1] == "Source: Open-Meteo" and len(lines) == 18
    assert told == ["Looking up the weather in paris"]
    assert service.asked[1]["latitude"] == ["48.85"]


@pytest.mark.parametrize("place", ["Paris, Texas", "Paris, united states", "Paris,US"])
async def test_the_other_paris(place: str) -> None:
    service = OpenMeteo(FRANCE, TEXAS)
    result = await Weather(print, fetch=service).run({"place": place})
    assert "Paris, Texas, United States" in result.output
    assert service.asked[0]["name"] == ["Paris"] and service.asked[1]["latitude"] == ["33.66"]


async def test_no_such_place() -> None:
    with pytest.raises(ToolError, match=r"There are: Paris, Île-de-France, France; Paris, Texas"):
        await Weather(print, fetch=OpenMeteo(FRANCE, TEXAS)).run({"place": "Paris, Peru"})
    with pytest.raises(ToolError, match="only the town and the country"):
        await Weather(print, fetch=OpenMeteo()).run({"place": "Nowhere"})
    for place in (None, " ", "x" * 81):
        with pytest.raises(ToolError, match="name of a town"):
            Weather(print, fetch=OpenMeteo()).preview({"place": place})


async def test_a_service_that_fails() -> None:
    def offline(url: str, body: Any = None, headers: Any = None) -> Any:
        raise OnlineError("Is the PC online?")

    with pytest.raises(ToolError, match="online"):
        await Weather(print, fetch=offline).run({"place": "Paris"})
    for broken in ('{"current": {}}', '{"current": []}', "[1]"):
        with pytest.raises(ToolError, match="unreadable"):
            await Weather(print, fetch=OpenMeteo(FRANCE, sky=json.loads(broken))).run(
                {"place": "Paris"}
            )
