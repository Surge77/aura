"""The command line."""

import argparse

from weather import cache, client, show

MOST_DAYS = 7


def main():
    parser = argparse.ArgumentParser(prog="weather")
    parser.add_argument("city")
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--unit", choices=["c", "f"], default="c")
    args = parser.parse_args()
    if not 1 <= args.days <= MOST_DAYS:
        parser.error(f"--days must be 1 to {MOST_DAYS}")
    forecast = cache.get(args.city, args.days)
    if forecast is None:
        forecast = client.fetch(args.city, args.days)
        cache.put(args.city, args.days, forecast)
    show.table(forecast, args.unit)
