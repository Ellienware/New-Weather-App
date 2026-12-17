from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from .location import Place


@dataclass(frozen=True)
class CurrentWeather:
    time: str
    temperature: float | None = None
    feels_like: float | None = None 
    humidity: float | None = None 
    wind_speed: float | None = None
    pressure: float | None = None 
    weather_code: int | None = None
    is_day: bool = True
    wind_direction: float | None = None 
    wind_gusts: float | None = None
    precipitation: float | None = None 
    cloud_cover: float | None = None 
    visibility: float | None = None 
    dew_point: float | None = None
    uv_index: float | None = None 


@dataclass(frozen=True)
class HourlyForecast:

    time: str
    temperature: float | None = None
    rain_probability: float | None = None
    weather_code: int | None = None
    is_day: bool = True
    feels_like: float | None = None
    wind_speed: float | None = None 
    wind_gusts: float | None = None 


@dataclass(frozen=True)
class DailyForecast:

    date: str
    weather_code: int | None = None
    temp_min: float | None = None 
    temp_max: float | None = None 
    rain_probability: float | None = None
    sunrise: str | None = None
    sunset: str | None = None
    uv_index: float | None = None
    precipitation_sum: float | None = None 
    wind_max: float | None = None 
    daylight_duration: float | None = None 


@dataclass(frozen=True)
class PollenReading:

    kind: str
    grains: float | None = None


@dataclass(frozen=True)
class AirQuality:

    us_aqi: float | None = None
    pm2_5: float | None = None 
    pm10: float | None = None  
    ozone: float | None = None 
    nitrogen_dioxide: float | None = None 
    carbon_monoxide: float | None = None 
    sulphur_dioxide: float | None = None 

    us_aqi_pm2_5: float | None = None
    us_aqi_pm10: float | None = None
    us_aqi_ozone: float | None = None
    us_aqi_nitrogen_dioxide: float | None = None
    us_aqi_carbon_monoxide: float | None = None
    us_aqi_sulphur_dioxide: float | None = None
    pollen: tuple[PollenReading, ...] = ()
    outlook: tuple[tuple[str, float | None], ...] = ()
    time: str | None = None 


@dataclass(frozen=True)
class WeatherData:

    place: Place
    current: CurrentWeather
    hourly: tuple[HourlyForecast, ...] = ()
    daily: tuple[DailyForecast, ...] = ()
    utc_offset_seconds: int = 0
    fetched_at: datetime | None = None 
    air_quality: AirQuality | None = None 

    raw: dict[str, Any] | None = field(default=None, compare=False, repr=False)

    def to_local(self, moment_utc: datetime) -> datetime:
    
        return moment_utc.astimezone(timezone(timedelta(seconds=self.utc_offset_seconds)))

    def local_now(self, now_utc: datetime | None = None) -> datetime:
    
        return self.to_local(now_utc or datetime.now(timezone.utc))
