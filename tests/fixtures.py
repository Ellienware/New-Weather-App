"""Shared test data and fakes. Importing this module also puts the project root on
sys.path (built from this file's location, so tests run from any directory)."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import requests  # noqa: E402

from weather_dashboard.models import Place, WeatherData  # noqa: E402
from weather_dashboard.services.air_quality_service import AirQualityService  # noqa: E402
from weather_dashboard.services.geocoding_service import GeocodingService  # noqa: E402
from weather_dashboard.services.http_client import HttpClient  # noqa: E402
from weather_dashboard.services.parsers import parse_weather_data  # noqa: E402
from weather_dashboard.services.weather_service import WeatherService, utc_now  # noqa: E402

PLACE = Place("Durban", "South Africa", -29.86, 31.02)
PLACE_JSON = {"name": "Durban", "country": "South Africa", "latitude": -29.86, "longitude": 31.02}


def make_hourly(hours=48):
    """Hourly arrays beginning at 2026-11-29T00:00."""
    times = [f"2026-11-{29 + h // 24:02d}T{h % 24:02d}:00" for h in range(hours)]
    return {
        "time": times,
        "temperature_2m": [10.0 + h for h in range(hours)],
        "precipitation_probability": [h % 100 for h in range(hours)],
        "weather_code": [0] * hours,
        "is_day": [1 if 5 <= h % 24 < 19 else 0 for h in range(hours)],
        "apparent_temperature": [11.5 + h for h in range(hours)],
        "wind_speed_10m": [5.0 + (h % 12) * 1.5 for h in range(hours)],
        "wind_gusts_10m": [9.0 + (h % 12) * 2.5 for h in range(hours)],
    }


def make_daily():
    return {
        "time": ["2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"],
        "weather_code": [0, 3, 63, 71, 95, 2],
        "temperature_2m_max": [24.4, 22.0, 19.5, 5.0, 18.0, 21.0],
        "temperature_2m_min": [15.2, 14.0, 12.5, -1.0, 11.0, 13.0],
        "sunrise": [f"2026-11-{29 + i:02d}T04:55" if i < 2 else f"2026-12-{i - 1:02d}T04:56"
                    for i in range(6)],
        "sunset": [f"2026-11-{29 + i:02d}T18:40" if i < 2 else f"2026-12-{i - 1:02d}T18:41"
                   for i in range(6)],
        "precipitation_probability_max": [10, 30, 80, 60, 90, None],
        "uv_index_max": [9.6, 7.0, 3.2, 1.0, 4.0, 5.0],
        "precipitation_sum": [0.0, 1.25, 12.4, 3.0, 20.0, None],
        "wind_speed_10m_max": [22.1, 18.0, 35.5, 12.0, 48.0, 15.0],
        "daylight_duration": [49500.0, 49560.0, 49620.0, 49680.0, 49740.0, 49800.0],
    }


def make_payload():
    return {
        "utc_offset_seconds": 7200,
        "current": {
            "time": "2026-11-29T10:45",
            "temperature_2m": 22.4,
            "relative_humidity_2m": 70,
            "apparent_temperature": 24.1,
            "is_day": 1,
            "wind_speed_10m": 12.3,
            "pressure_msl": 1015.4,
            "weather_code": 2,
            "wind_direction_10m": 225,
            "wind_gusts_10m": 25.2,
            "precipitation": 0.4,
            "cloud_cover": 40,
            "visibility": 24140.0,
            "dew_point_2m": 16.6,
            "uv_index": 6.3,
        },
        "hourly": make_hourly(),
        "daily": make_daily(),
    }


def make_air_payload():
    """A full answer outside Europe: every pollutant and sub-index, no pollen (null),
    and 48 hours of US AQI for the outlook (from 2026-11-29T00:00)."""
    hours = 48
    return {
        "utc_offset_seconds": 7200,
        "current": {
            "time": "2026-11-29T10:45", "us_aqi": 42, "pm2_5": 8.4, "pm10": 15.0,
            "ozone": 61.0, "nitrogen_dioxide": 12.3, "carbon_monoxide": 182.0, "sulphur_dioxide": 4.1,
            "us_aqi_pm2_5": 35, "us_aqi_pm10": 14, "us_aqi_ozone": 42, "us_aqi_nitrogen_dioxide": 11,
            "us_aqi_carbon_monoxide": 2, "us_aqi_sulphur_dioxide": 3,
            "grass_pollen": None, "birch_pollen": None, "alder_pollen": None,
            "mugwort_pollen": None, "olive_pollen": None, "ragweed_pollen": None,
        },
        "hourly": {
            "time": [f"2026-11-{29 + h // 24:02d}T{h % 24:02d}:00" for h in range(hours)],
            "us_aqi": [30 + (h % 24) * 2 for h in range(hours)],
        },
    }


def place_for(name):
    """Durban keeps its real coordinates; any other name gets its own stable spot, so
    different test cities are different places (favourites/recents key on location)."""
    if name == "Durban":
        return Place(name, "South Africa", -29.86, 31.02)
    seed = sum(ord(c) * (i + 1) for i, c in enumerate(name))
    return Place(name, "South Africa", -60 + seed % 120 + 0.25, -170 + (seed * 7) % 340 + 0.25)


def make_forecast(name="Durban"):
    return parse_weather_data(place_for(name), make_payload())


def make_services(get, clock=utc_now):
    """The real services wired to a fake HTTP function, with instant retries."""
    client = HttpClient(get, retry_delay=0, sleep=lambda seconds: None)
    geocoder = GeocodingService(client)
    return SimpleNamespace(
        client=client,
        geocoder=geocoder,
        weather=WeatherService(client, geocoder, clock=clock),
        air=AirQualityService(client),
    )


@contextmanager
def fake_http(clock=utc_now, **mock_kwargs) -> Iterator[tuple[mock.Mock, SimpleNamespace]]:
    """`with fake_http(side_effect=[...]) as (get, svc):` gives a mock HTTP function
    (same arguments as mock.Mock) and fresh services that use it."""
    get = mock.Mock(**mock_kwargs)
    yield get, make_services(get, clock=clock)


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(response=self)

    def json(self):
        return self.payload


__all__ = ["PLACE", "PLACE_JSON", "make_hourly", "make_daily", "make_payload",
           "make_air_payload", "make_forecast", "place_for", "FakeResponse", "WeatherData",
           "make_services", "fake_http", "PROJECT_DIR"]
