"""The weather, from Open-Meteo: free for private use, and no key. Web pages are no good for this:
two of the first pages found for one town and day said 0% and 63% chance of rain."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any, cast
from urllib.parse import urlencode

from jarvis.online import Fetch, OnlineError, fetch
from jarvis.tools.base import Capability, ToolError, ToolResult

PLACES = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
MAX_PLACE_CHARS = 80
_DAYS = 7
_EVERY_THIRD_HOUR = slice(2, 24, 3)

_SKY = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    **dict.fromkeys((45, 48), "fog"),
    **dict.fromkeys((51, 53, 55), "drizzle"),
    **dict.fromkeys((56, 57, 66, 67), "freezing rain"),
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow",
    80: "light showers",
    81: "showers",
    82: "violent showers",
    **dict.fromkeys((85, 86), "snow showers"),
    95: "thunderstorm",
    **dict.fromkeys((96, 99), "thunderstorm with hail"),
}


class Weather:
    name = "weather"
    description = "The weather now, in the next hours and for a week, anywhere."
    capability = Capability.LOOKUP
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "place": {
                "type": "string",
                "description": "A town; if there are several, 'Paris, Texas'. Ask if you do not "
                "know where the user is",
            }
        },
        "required": ["place"],
    }

    def __init__(self, announce: Callable[[str], None], *, fetch: Fetch = fetch) -> None:
        self._announce = announce
        self._fetch = fetch

    def preview(self, args: Mapping[str, Any]) -> str:
        return f"Ask Open-Meteo for the weather in:\n{_place(args)}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        place = _place(args)
        self._announce(f"Looking up the weather in {place}")
        try:
            return ToolResult(await asyncio.to_thread(self._look_up, place))
        except OnlineError as exc:
            raise ToolError(str(exc)) from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ToolError("Open-Meteo sent something unreadable.") from exc

    def _look_up(self, place: str) -> str:
        town, *where = (part.strip() for part in place.split(","))
        asked = urlencode({"name": town, "count": 10, "language": "en"})
        places: list[dict[str, Any]] = self._fetch(f"{PLACES}?{asked}").get("results") or []
        fits = [p for p in places if all(_lies_in(p, part) for part in where if part)]
        if not fits:
            others = "; ".join(_named(p) for p in places[:5])
            hint = f" There are: {others}." if others else " Give only the town and the country."
            raise ToolError(f"No place found for {place!r}.{hint}")
        spot = fits[0]
        asked = urlencode(
            {
                "latitude": spot["latitude"],
                "longitude": spot["longitude"],
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,"
                "wind_speed_10m",
                "hourly": "temperature_2m,precipitation_probability,weather_code",
                "daily": "weather_code,temperature_2m_min,temperature_2m_max,"
                "precipitation_probability_max,sunrise,sunset",
                "timezone": "auto",
                "forecast_days": _DAYS + 1,  # the first may be yesterday there
            }
        )
        return f"Weather in {_named(spot)}\n{_told(town, self._fetch(f'{FORECAST}?{asked}'))}"


def _place(args: Mapping[str, Any]) -> str:
    place = args.get("place")
    place = " ".join(place.split()) if isinstance(place, str) else ""
    if not place or len(place) > MAX_PLACE_CHARS:
        raise ToolError("'place' must be the name of a town")
    return place


def _lies_in(place: Mapping[str, Any], part: str) -> bool:
    names = (place.get(key) for key in ("admin1", "admin2", "country", "country_code"))
    return any(part.casefold() in str(name).casefold() for name in names if name)


def _named(place: Mapping[str, Any]) -> str:
    names = (place.get(key) for key in ("name", "admin1", "country"))
    return ", ".join(str(name) for name in names if name)


def _told(town: str, sky: Any) -> str:
    """The town stands in each line of the days: asked about two, the model mixed them up."""
    now = cast("dict[str, Any]", sky["current"])
    at = datetime.fromisoformat(now["time"])
    lines = [
        f"Now, {at:%H:%M} on {at:%A} there: {now['temperature_2m']:.0f} °C, feels like "
        f"{now['apparent_temperature']:.0f}, {_sky(now)}, humidity "
        f"{now['relative_humidity_2m']}%, wind {now['wind_speed_10m']:.0f} km/h"
    ]
    hours = [h for h in _rows(sky["hourly"]) if h["at"] > at][_EVERY_THIRD_HOUR]
    lines += [
        f"{hour['at']:%H:%M}: {hour['temperature_2m']:.0f} °C, {_sky(hour)}, "
        f"rain {_percent(hour['precipitation_probability'])}"
        for hour in hours
    ]
    days = [d for d in _rows(sky["daily"]) if d["at"].date() >= at.date()][:_DAYS]
    lines += [
        f"{town}, {_day((day['at'].date() - at.date()).days, day['at'])}: "
        f"{day['temperature_2m_min']:.0f} to {day['temperature_2m_max']:.0f} °C, {_sky(day)}, "
        f"rain {_percent(day['precipitation_probability_max'])}, "
        f"sun {day['sunrise'][-5:]} to {day['sunset'][-5:]}"
        for day in days
    ]
    return "\n".join([*lines, "Source: Open-Meteo"])


def _day(ahead: int, at: datetime) -> str:
    return f"{('today, ', 'tomorrow, ')[ahead] if ahead < 2 else ''}{at:%A}"


def _rows(columns: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One for each hour or day, with its time as `at`."""
    rows = [dict(zip(columns, row, strict=True)) for row in zip(*columns.values(), strict=True)]
    return [{**row, "at": datetime.fromisoformat(row["time"])} for row in rows]


def _sky(row: Mapping[str, Any]) -> str:
    return _SKY.get(row["weather_code"], "mixed weather")


def _percent(chance: float | None) -> str:
    return "unknown" if chance is None else f"{chance:.0f}%"
