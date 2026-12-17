from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone

from ..config import FORECAST_DAYS, FORECAST_URL
from ..models import Place, WeatherData
from .geocoding_service import GeocodingService
from .http_client import HttpClient, translate_errors
from .parsers import parse_weather_data

log = logging.getLogger(__name__)

CURRENT_VARS = (
    "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,"
    "wind_speed_10m,pressure_msl,weather_code,"
    "wind_direction_10m,wind_gusts_10m,precipitation,cloud_cover,visibility,"
    "dew_point_2m,uv_index"
)
HOURLY_VARS = (
    "temperature_2m,precipitation_probability,weather_code,is_day,"
    "apparent_temperature,wind_speed_10m,wind_gusts_10m"
)
DAILY_VARS = (
    "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,"
    "precipitation_probability_max,uv_index_max,"
    "precipitation_sum,wind_speed_10m_max,daylight_duration"
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WeatherService:

    def __init__(
        self,
        client: HttpClient,
        geocoder: GeocodingService,
        clock: Callable[[], datetime] = utc_now,
    ):
        self._client = client
        self._geocoder = geocoder
        self._clock = clock

    def fetch(self, target: str | Place) -> WeatherData:

        place = target if isinstance(target, Place) else self._geocoder.geocode(target)
        return self.fetch_for_place(place)

    def fetch_for_place(self, place: Place) -> WeatherData:
        with translate_errors():
            data = self._client.get_json(
                FORECAST_URL,
                {
                    "latitude": place.latitude,
                    "longitude": place.longitude,
                    "current": CURRENT_VARS,
                    "hourly": HOURLY_VARS,
                    "daily": DAILY_VARS,
                    "forecast_days": FORECAST_DAYS,
                    "timezone": "auto",
                    "temperature_unit": "celsius",
                    "wind_speed_unit": "kmh",
                },
            )
            log.debug("forecast response: %s", data)
            return parse_weather_data(place, data, fetched_at=self._clock())
