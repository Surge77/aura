"""Prints the forecast."""

from rich.console import Console
from rich.table import Table

from weather.units import fahrenheit, wind_name


def table(forecast, unit):
    rows = Table("Day", "High", "Wind")
    for day in forecast:
        high = fahrenheit(day["high"]) if unit == "f" else day["high"]
        rows.add_row(day["name"], f"{high}\N{DEGREE SIGN}", wind_name(day["wind"]))
    Console().print(rows)
