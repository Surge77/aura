"""Units, and names for the wind."""


def fahrenheit(celsius):
    return round(celsius * 9 / 5 + 32)


def wind_name(kmh):
    if kmh < 6:
        return "calm"
    if kmh < 39:
        return "breeze"
    return "strong wind" if kmh < 75 else "storm"
