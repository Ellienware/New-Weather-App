from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from ..config import FORECAST_DAYS, HOURS_SHOWN
from ..models import (
    AirQuality,
    Coordinates,
    CurrentWeather,
    DailyForecast,
    HourlyForecast,
    Place,
    PollenReading,
    WeatherData,
)

DAILY_KEYS = (
    "weather_code", "temperature_2m_min", "temperature_2m_max", "sunrise", "sunset",
    "precipitation_probability_max", "uv_index_max",
    "precipitation_sum", "wind_speed_10m_max", "daylight_duration",
)


def _column(block: dict[str, Any], key: str, length: int) -> list[Any]:
    """block[key] padded with None to `length` (a missing column is all None)."""
    values = list(block.get(key) or [])
    return values + [None] * (length - len(values))


def _flag(value: Any) -> bool:
    """Open-Meteo's 0/1 flags; a missing flag means 'day' (the safe default)."""
    return True if value is None else bool(value)


def parse_place(result: dict[str, Any]) -> Place:
    """One geocoding result. Strict: missing name/coordinates raise."""
    return Place(
        name=result["name"],
        country=result.get("country") or "",
        latitude=float(result["latitude"]),
        longitude=float(result["longitude"]),
        admin1=result.get("admin1") or "",
    )


# Nominatim address fields, most specific settlement first.
SETTLEMENT_KEYS = ("city", "town", "village", "municipality", "hamlet", "suburb", "city_district", "county")
REGION_KEYS = ("state", "province", "region", "state_district")


def parse_reverse_place(data: Any, at: Coordinates) -> Place | None:
    """A Nominatim reverse-geocoding answer -> a Place at `at` (the user's own,
    rounded coordinates: the weather is for where they are, not for the centre of
    the town the name belongs to). None if there is no usable name."""
    if not isinstance(data, dict) or "error" in data:
        return None
    address = data.get("address")
    if not isinstance(address, dict):
        return None
    name = next((address[k] for k in SETTLEMENT_KEYS if isinstance(address.get(k), str) and address[k]), "")
    region = next((address[k] for k in REGION_KEYS if isinstance(address.get(k), str) and address[k]), "")
    country = address.get("country") if isinstance(address.get("country"), str) else ""
    if not name:
        name, region = region, ""  # e.g. a rural spot: name it after the province
    if not name:
        return None
    return Place(name=name, country=country, latitude=at.latitude, longitude=at.longitude, admin1=region)


def parse_current(block: dict[str, Any]) -> CurrentWeather:
    """The "current" block. Its time is required; every value is optional."""
    return CurrentWeather(
        time=block["time"],
        temperature=block.get("temperature_2m"),
        feels_like=block.get("apparent_temperature"),
        humidity=block.get("relative_humidity_2m"),
        wind_speed=block.get("wind_speed_10m"),
        pressure=block.get("pressure_msl"),
        weather_code=block.get("weather_code"),
        is_day=_flag(block.get("is_day")),
        wind_direction=block.get("wind_direction_10m"),
        wind_gusts=block.get("wind_gusts_10m"),
        precipitation=block.get("precipitation"),
        cloud_cover=block.get("cloud_cover"),
        visibility=block.get("visibility"),
        dew_point=block.get("dew_point_2m"),
        uv_index=block.get("uv_index"),
    )


def parse_hourly(
    block: dict[str, Any] | None, current_time: str, count: int = HOURS_SHOWN
) -> tuple[HourlyForecast, ...]:
    """Next `count` hours, starting from the hour that contains current_time.

    If every hour is already in the past, returns () rather than showing old data.
    """
    if not block or not block.get("time"):
        return ()
    times = block["time"]
    length = len(times)
    start = current_time[:13] + ":00"
    first = next((i for i, t in enumerate(times) if t >= start), None)
    if first is None:
        return ()
    temps = _column(block, "temperature_2m", length)
    rain = _column(block, "precipitation_probability", length)
    codes = _column(block, "weather_code", length)
    days = _column(block, "is_day", length)
    # Added later: a forecast saved by an older version lacks these (all None).
    feels = _column(block, "apparent_temperature", length)
    wind = _column(block, "wind_speed_10m", length)
    gusts = _column(block, "wind_gusts_10m", length)
    return tuple(
        HourlyForecast(
            time=times[i], temperature=temps[i], rain_probability=rain[i],
            weather_code=codes[i], is_day=_flag(days[i]),
            feels_like=feels[i], wind_speed=wind[i], wind_gusts=gusts[i],
        )
        for i in range(first, min(first + count, length))
    )


def parse_daily(
    block: dict[str, Any] | None, days: int = FORECAST_DAYS, from_date: str | None = None
) -> tuple[DailyForecast, ...]:
    """Up to `days` days. With `from_date` ('2026-11-30'), days before it are
    skipped, so a forecast saved yesterday starts at today when reopened."""
    if not block or not block.get("time"):
        return ()
    all_dates = block["time"]
    start = 0
    if from_date:
        start = next((i for i, d in enumerate(all_dates) if d >= from_date), len(all_dates))
    end = min(start + days, len(all_dates))
    cols = {key: _column(block, key, end) for key in DAILY_KEYS}
    return tuple(
        DailyForecast(
            date=all_dates[i],
            weather_code=cols["weather_code"][i],
            temp_min=cols["temperature_2m_min"][i],
            temp_max=cols["temperature_2m_max"][i],
            rain_probability=cols["precipitation_probability_max"][i],
            sunrise=cols["sunrise"][i],
            sunset=cols["sunset"][i],
            uv_index=cols["uv_index_max"][i],
            precipitation_sum=cols["precipitation_sum"][i],
            wind_max=cols["wind_speed_10m_max"][i],
            daylight_duration=cols["daylight_duration"][i],
        )
        for i in range(start, end)
    )


def parse_weather_data(
    place: Place,
    data: dict[str, Any],
    fetched_at: datetime | None = None,
    now_local: str | None = None,
) -> WeatherData:
    """A full forecast response. The "current" block is required.

    `now_local` ('2026-11-29T13:20', the place's clock) re-anchors the hourly and
    daily lists when re-parsing a saved response later; by default they start at
    the response's own current time.
    """
    current = parse_current(data["current"])
    anchor = now_local or current.time
    return WeatherData(
        place=place,
        current=current,
        hourly=parse_hourly(data.get("hourly"), anchor),
        daily=parse_daily(data.get("daily"), from_date=now_local[:10] if now_local else None),
        utc_offset_seconds=int(data.get("utc_offset_seconds") or 0),
        fetched_at=fetched_at,
        raw=data,
    )


POLLUTANTS = ("pm2_5", "pm10", "ozone", "nitrogen_dioxide", "carbon_monoxide", "sulphur_dioxide")
POLLEN_KINDS = ("grass", "birch", "alder", "mugwort", "olive", "ragweed")
OUTLOOK_HOURS = 24


def _measure(value: Any) -> float | None:
    """A usable, non-negative number, or None (missing, null, text, bool, NaN)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if math.isnan(number) or math.isinf(number) or number < 0:
        return None
    return number


def parse_air_quality(data: dict[str, Any]) -> AirQuality:
    """The air-quality response. Its "current" block is required; every value in
    it is optional (Open-Meteo returns null where a model has no data, e.g. pollen
    outside Europe). The outlook is the next 24 hours of US AQI from the current hour."""
    current = data["current"]
    if not isinstance(current, dict):
        raise TypeError("current block is not an object")
    values = {name: _measure(current.get(name)) for name in POLLUTANTS}
    indices = {f"us_aqi_{name}": _measure(current.get(f"us_aqi_{name}")) for name in POLLUTANTS}
    pollen = tuple(
        PollenReading(kind, grains)
        for kind in POLLEN_KINDS
        if (grains := _measure(current.get(f"{kind}_pollen"))) is not None
    )
    time = current.get("time") if isinstance(current.get("time"), str) else None
    return AirQuality(
        us_aqi=_measure(current.get("us_aqi")),
        **values,
        **indices,
        pollen=pollen,
        outlook=_outlook(data.get("hourly"), time),
        time=time,
    )


def _outlook(block: Any, current_time: str | None) -> tuple[tuple[str, float | None], ...]:
    if not isinstance(block, dict) or not isinstance(block.get("time"), list):
        return ()
    times = block["time"]
    values = _column(block, "us_aqi", len(times))
    start = (current_time or "")[:13]  # the current hour ("2026-11-29T10"); "" keeps all
    first = next((i for i, t in enumerate(times) if isinstance(t, str) and t[:13] >= start), None)
    if first is None:
        return ()
    last = min(first + OUTLOOK_HOURS, len(times))
    return tuple((times[i], _measure(values[i])) for i in range(first, last))
