"""WMO weather codes -> description, Material icon name and card colours."""

from __future__ import annotations

# code -> (description, Material icon name)
WEATHER_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear sky", "WB_SUNNY"),
    1: ("Mainly clear", "WB_SUNNY"),
    2: ("Partly cloudy", "WB_CLOUDY"),
    3: ("Overcast", "CLOUD"),
    45: ("Fog", "FOGGY"),
    48: ("Freezing fog", "FOGGY"),
    51: ("Light drizzle", "GRAIN"),
    53: ("Drizzle", "GRAIN"),
    55: ("Heavy drizzle", "GRAIN"),
    56: ("Freezing drizzle", "GRAIN"),
    57: ("Heavy freezing drizzle", "GRAIN"),
    61: ("Light rain", "UMBRELLA"),
    63: ("Rain", "UMBRELLA"),
    65: ("Heavy rain", "UMBRELLA"),
    66: ("Freezing rain", "UMBRELLA"),
    67: ("Heavy freezing rain", "UMBRELLA"),
    71: ("Light snow", "AC_UNIT"),
    73: ("Snow", "AC_UNIT"),
    75: ("Heavy snow", "AC_UNIT"),
    77: ("Snow grains", "AC_UNIT"),
    80: ("Rain showers", "UMBRELLA"),
    81: ("Rain showers", "UMBRELLA"),
    82: ("Violent showers", "UMBRELLA"),
    85: ("Snow showers", "AC_UNIT"),
    86: ("Heavy snow showers", "AC_UNIT"),
    95: ("Thunderstorm", "THUNDERSTORM"),
    96: ("Thunderstorm with hail", "THUNDERSTORM"),
    99: ("Thunderstorm with hail", "THUNDERSTORM"),
}

UNKNOWN: tuple[str, str] = ("Unknown conditions", "CLOUD")
NIGHT_ICONS: dict[str, str] = {"WB_SUNNY": "NIGHTLIGHT_ROUND"}

# Hero card gradient per weather "mood". PALETTES (dark theme) keep white text above
# 4.5:1; LIGHT_PALETTES are soft pastels that keep dark ink text above 4.5:1
# (tests/test_weather_codes.py checks both).
PALETTES: dict[str, tuple[str, str]] = {
    # Deep enough that white text keeps 4.5:1 even with the hero's frosted tiles and
    # every weather effect (clouds, rain, snow, a lightning flash) drawn on top.
    "clear": ("#8C3410", "#6B2A0E"),
    "cloud": ("#3E4A5C", "#1E293B"),
    "overcast": ("#374151", "#1F2937"),
    "fog": ("#3B4757", "#1E2733"),
    "rain": ("#1E40AF", "#1E3A8A"),
    "snow": ("#0C4A6E", "#1E3A8A"),
    "storm": ("#4C1D95", "#1E1B4B"),
    "night": ("#2B2875", "#0F172A"),
}
LIGHT_PALETTES: dict[str, tuple[str, str]] = {
    "clear": ("#FFE8B8", "#FFC48A"),
    "cloud": ("#E6ECF5", "#C9D5E6"),
    "overcast": ("#DCE2EA", "#BAC4D0"),
    "fog": ("#E9EDF1", "#CBD3DB"),
    "rain": ("#D3E5FF", "#A9C8F5"),
    "snow": ("#E8F5FF", "#C4E2F7"),
    "storm": ("#E2DBFF", "#BDAFF5"),
    "night": ("#DCE0F7", "#B6BEEA"),
}

_RAIN = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82}
_SNOW = {71, 73, 75, 77, 85, 86}
_STORM = {95, 96, 99}
_FOG = {45, 48}


def describe(code: int | None, is_day: bool = True) -> tuple[str, str]:
    """(description, icon name). Unknown or missing codes never fail."""
    description, icon = WEATHER_CODES.get(code, UNKNOWN) if code is not None else UNKNOWN
    if not is_day:
        icon = NIGHT_ICONS.get(icon, icon)
    return description, icon


def mood_for(code: int | None, is_day: bool = True) -> str:
    """The weather's look: 'clear', 'cloud', 'overcast', 'fog', 'rain', 'snow',
    'storm' or 'night' (a clear or partly cloudy night)."""
    if code in _STORM:
        return "storm"
    if code in _RAIN:
        return "rain"
    if code in _SNOW:
        return "snow"
    if code in _FOG:
        return "fog"
    if code == 3:
        return "overcast"
    if not is_day:
        return "night"
    if code in (0, 1):
        return "clear"
    return "cloud"


def palette_for(code: int | None, is_day: bool = True, dark: bool = True) -> tuple[str, str]:
    """Gradient (start, end) for the current-weather card in the given theme."""
    return (PALETTES if dark else LIGHT_PALETTES)[mood_for(code, is_day)]


def palette_for_mood(mood: str, dark: bool = True) -> tuple[str, str]:
    palettes = PALETTES if dark else LIGHT_PALETTES
    return palettes.get(mood, palettes["cloud"])
