"""Numbers -> display strings. Missing values (None, NaN, infinity) always become
DASH, so a gap in the data never breaks the screen. Unit maths and rounding live in
unit_converter.py; every weather value here takes the unit for its own measurement."""

from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal

from . import unit_converter as convert
from .unit_converter import (
    PRECISION,
    DistanceUnit,
    PrecipitationUnit,
    PressureUnit,
    TemperatureUnit,
    Unit,
    WindSpeedUnit,
    round_half_up,
    round_to,
    symbol,
)

DASH = "—"

COMPASS_POINTS = (
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
)
# WHO UV index categories.
UV_BANDS: tuple[tuple[int, str], ...] = ((2, "Low"), (5, "Moderate"), (7, "High"), (10, "Very high"))
UV_TOP = "Extreme"
# US EPA AQI categories (as listed in the Open-Meteo air-quality docs).
AQI_BANDS: tuple[tuple[int, str], ...] = (
    (50, "Good"), (100, "Moderate"), (150, "Unhealthy for sensitive groups"),
    (200, "Unhealthy"), (300, "Very unhealthy"),
)
AQI_TOP = "Hazardous"


def is_missing(value: float | None) -> bool:
    """No usable number: None, NaN or ±infinity."""
    return value is None or not math.isfinite(value)


def number(value: float, places: int, keep_zeros: bool = False) -> str:
    """Half-up rounded to `places`; trailing zeros dropped unless keep_zeros:
    number(12.0, 1) -> '12', number(0.5, 2, keep_zeros=True) -> '0.50'."""
    text = f"{round_to(value, places):.{places}f}"
    if not keep_zeros and "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def display_number(value: float, unit: Unit) -> Decimal:
    """An already-converted value rounded exactly as it is shown (for comparing
    and subtracting displayed values without rounding surprises)."""
    return round_to(value, PRECISION[unit][0])


def measurement(value: float, unit: Unit) -> str:
    """An already-converted value with its unit's precision and symbol: '7.6 mph'."""
    places, keep_zeros = PRECISION[unit]
    return f"{number(value, places, keep_zeros)} {symbol(unit)}"


# ---- Weather values (input always in the metric source unit) ---------------------------
def temp_number(
    celsius: float | None, unit: TemperatureUnit = TemperatureUnit.CELSIUS
) -> int | None:
    """The whole number shown on screen (charts plot exactly what labels say)."""
    if is_missing(celsius):
        return None
    return round_half_up(convert.temperature(celsius, unit))


def temp(
    celsius: float | None,
    unit: TemperatureUnit = TemperatureUnit.CELSIUS,
    with_unit: bool = False,
) -> str:
    """'23°', or '23°C' / '73°F' with_unit. Short form is for lists where the unit
    is shown once nearby (hourly, daily); it is always the same unit."""
    value = temp_number(celsius, unit)
    if value is None:
        return DASH
    return f"{value}{symbol(unit) if with_unit else '°'}"


def wind(kmh: float | None, unit: WindSpeedUnit = WindSpeedUnit.KMH) -> str:
    if is_missing(kmh):
        return DASH
    return measurement(convert.wind_speed(kmh, unit), unit)


def pressure(hpa: float | None, unit: PressureUnit = PressureUnit.HPA) -> str:
    if is_missing(hpa):
        return DASH
    return measurement(convert.pressure(hpa, unit), unit)


def precipitation(mm: float | None, unit: PrecipitationUnit = PrecipitationUnit.MM) -> str:
    if is_missing(mm):
        return DASH
    return measurement(convert.precipitation(mm, unit), unit)


def visibility(metres: float | None, unit: DistanceUnit = DistanceUnit.KM) -> str:
    """Whole numbers from 10 up (24.1 km reads as noise), one decimal below."""
    if is_missing(metres):
        return DASH
    value = convert.distance(metres, unit)
    places = 0 if round_to(value, 1) >= 10 else PRECISION[unit][0]
    return f"{number(value, places)} {symbol(unit)}"


def percent(value: float | None) -> str:
    return DASH if is_missing(value) else f"{round_half_up(value)}%"


def whole(value: float | None) -> str:
    return DASH if is_missing(value) else str(round_half_up(value))


def uv(value: float | None) -> str:
    return whole(value)


def concentration(value: float | None) -> str:
    return DASH if is_missing(value) else f"{number(value, 1)} µg/m³"


def compass(degrees: float | None) -> str:
    """Wind 'from' direction: 225 -> 'SW'."""
    if is_missing(degrees):
        return DASH
    return COMPASS_POINTS[int((degrees % 360) / 22.5 + 0.5) % 16]


# ---- Categories ------------------------------------------------------------------------
def _band(value: float | None, bands: tuple[tuple[int, str], ...], top: str) -> str:
    if is_missing(value):
        return DASH
    rounded = round_half_up(value)
    return next((label for limit, label in bands if rounded <= limit), top)


def uv_level(value: float | None) -> str:
    return _band(value, UV_BANDS, UV_TOP)


def aqi_level(value: float | None) -> str:
    return _band(value, AQI_BANDS, AQI_TOP)


# ---- Time --------------------------------------------------------------------------------
def clock(iso: str | None) -> str:
    """'2026-11-29T05:12' -> '05:12'."""
    return iso[11:16] if iso and len(iso) >= 16 else DASH


def weekday(date: str) -> str:
    """'2026-11-30' -> 'Mon' (the input unchanged if it isn't a date)."""
    try:
        return datetime.fromisoformat(date).strftime("%a")
    except ValueError:
        return date


def day_and_date(date: str) -> str:
    """'2026-11-30' -> 'Mon 30 Nov' (the input unchanged if it isn't a date)."""
    try:
        day = datetime.fromisoformat(date[:10])
    except ValueError:
        return date
    return f"{day:%a} {day.day} {day:%b}"


def duration(seconds: float | None) -> str:
    """49500 -> '13h 45m'."""
    if is_missing(seconds):
        return DASH
    hours, minutes = divmod(round_half_up(seconds / 60), 60)
    return f"{hours}h {minutes:02d}m"


def freshness(fetched_at: datetime | None, now_utc: datetime) -> str:
    """How old the data is: 'just now', '3 min ago', '2 h ago', '1 d ago'."""
    if fetched_at is None:
        return ""
    minutes = int((now_utc - fetched_at).total_seconds() // 60)
    if minutes < 1:  # also covers a clock that went backwards
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 24 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // (24 * 60)} d ago"


# ---- Headings ------------------------------------------------------------------------------
def hours_title(count: int) -> str:
    return "Next hour" if count == 1 else f"Next {count} hours"


def days_title(count: int) -> str:
    return f"{count}-day forecast"
