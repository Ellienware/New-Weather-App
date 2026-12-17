from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..models import WeatherData
from ..utils import formatter as fmt
from ..utils.formatter import DASH
from ..utils.unit_converter import METRIC_UNITS, UnitSettings
from ..utils.weather_codes import describe, mood_for, palette_for
from .weather_scene import Scene, scene_for


@dataclass(frozen=True)
class HourView:
    time: str
    temp: str
    icon: str
    rain: str
    temp_value: int | None = None
    rain_value: float | None = None
    description: str = ""


@dataclass(frozen=True)
class DayView:
    day: str
    icon: str
    min: str
    max: str
    rain: str
    sunrise: str
    sunset: str
    uv: str
    precipitation: str = DASH
    wind_max: str = DASH
    daylight: str = DASH

    min_value: int | None = None
    max_value: int | None = None
    uv_level: str = DASH
    description: str = ""


@dataclass(frozen=True)
class WeatherView:
    city: str
    date_label: str
    updated_label: str
    temp: str
    description: str
    icon: str
    gradient: tuple[str, str]
    feels_like: str
    humidity: str
    wind: str
    pressure: str
    rain_chance: str
    uv_index: str
    sunrise: str
    sunset: str
    today_min: str
    today_max: str
    hourly: tuple[HourView, ...]
    daily: tuple[DayView, ...]
    full_city: str = "" 
    wind_direction: str = DASH 
    wind_degrees: float | None = None 
    gusts: str = DASH
    precipitation: str = DASH 
    cloud_cover: str = DASH
    visibility: str = DASH
    dew_point: str = DASH
    uv_now: str = DASH
    uv_level: str = DASH
    has_air_quality: bool = False
    aqi: str = DASH
    aqi_level: str = DASH
    pm2_5: str = DASH
    pm10: str = DASH
    mood: str = "cloud" 
    scene: Scene = scene_for(None) 


def build_hour_views(data: WeatherData, units: UnitSettings) -> tuple[HourView, ...]:

    first_is_now = bool(data.hourly) and data.hourly[0].time[:13] == data.current.time[:13]
    return tuple(
        HourView(
            time="Now" if i == 0 and first_is_now else fmt.clock(h.time),
            temp=fmt.temp(h.temperature, units.temperature),
            icon=describe(h.weather_code, h.is_day)[1],
            rain=fmt.percent(h.rain_probability),
            temp_value=fmt.temp_number(h.temperature, units.temperature),
            rain_value=h.rain_probability,
            description=describe(h.weather_code, h.is_day)[0],
        )
        for i, h in enumerate(data.hourly)
    )


def build_day_views(data: WeatherData, units: UnitSettings) -> tuple[DayView, ...]:
    return tuple(
        DayView(
            day="Today" if i == 0 else fmt.weekday(d.date),
            icon=describe(d.weather_code)[1],
            min=fmt.temp(d.temp_min, units.temperature),
            max=fmt.temp(d.temp_max, units.temperature),
            rain=fmt.percent(d.rain_probability),
            sunrise=fmt.clock(d.sunrise),
            sunset=fmt.clock(d.sunset),
            uv=fmt.uv(d.uv_index),
            precipitation=fmt.precipitation(d.precipitation_sum, units.precipitation),
            wind_max=fmt.wind(d.wind_max, units.wind_speed),
            daylight=fmt.duration(d.daylight_duration),
            min_value=fmt.temp_number(d.temp_min, units.temperature),
            max_value=fmt.temp_number(d.temp_max, units.temperature),
            uv_level=fmt.uv_level(d.uv_index),
            description=describe(d.weather_code)[0],
        )
        for i, d in enumerate(data.daily)
    )


def build_weather_view(
    data: WeatherData, units: UnitSettings = METRIC_UNITS, now_utc: datetime | None = None
) -> WeatherView:
    cur = data.current
    description, icon = describe(cur.weather_code, cur.is_day)
    local_now = data.local_now(now_utc)

    updated = data.to_local(data.fetched_at) if data.fetched_at else local_now
    hourly = build_hour_views(data, units)
    daily = build_day_views(data, units)
    first_is_now = bool(hourly) and hourly[0].time == "Now"
    today = daily[0] if daily else None
    today_uv = data.daily[0].uv_index if data.daily else None
    air = data.air_quality
    return WeatherView(
        city=data.place.label,
        date_label=f"{local_now:%A, %d %B}",
        updated_label=f"Updated {updated:%H:%M} · local time",
        temp=fmt.temp(cur.temperature, units.temperature, with_unit=True),
        description=description,
        icon=icon,
        gradient=palette_for(cur.weather_code, cur.is_day),
        mood=mood_for(cur.weather_code, cur.is_day),
        scene=scene_for(cur.weather_code, cur.is_day),
        feels_like=fmt.temp(cur.feels_like, units.temperature, with_unit=True),
        humidity=fmt.percent(cur.humidity),
        wind=fmt.wind(cur.wind_speed, units.wind_speed),
        pressure=fmt.pressure(cur.pressure, units.pressure),
        rain_chance=hourly[0].rain if first_is_now else DASH,
        uv_index=today.uv if today else DASH,
        sunrise=today.sunrise if today else DASH,
        sunset=today.sunset if today else DASH,
        today_min=today.min if today else DASH,
        today_max=today.max if today else DASH,
        hourly=hourly,
        daily=daily,
        full_city=data.place.full_label,
        wind_direction=fmt.compass(cur.wind_direction),
        wind_degrees=cur.wind_direction,
        gusts=fmt.wind(cur.wind_gusts, units.wind_speed),
        precipitation=fmt.precipitation(cur.precipitation, units.precipitation),
        cloud_cover=fmt.percent(cur.cloud_cover),
        visibility=fmt.visibility(cur.visibility, units.distance),
        dew_point=fmt.temp(cur.dew_point, units.temperature, with_unit=True),
        uv_now=fmt.uv(cur.uv_index),
        uv_level=fmt.uv_level(today_uv),
        has_air_quality=air is not None,
        aqi=fmt.whole(air.us_aqi) if air else DASH,
        aqi_level=fmt.aqi_level(air.us_aqi) if air else DASH,
        pm2_5=fmt.concentration(air.pm2_5) if air else DASH,
        pm10=fmt.concentration(air.pm10) if air else DASH,
    )
