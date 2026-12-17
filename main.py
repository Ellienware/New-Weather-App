from __future__ import annotations

from collections.abc import Awaitable, Callable

import flet as ft

from weather_dashboard import logging_config
from weather_dashboard.config import ASSETS_DIR
from weather_dashboard.dashboard import WeatherDashboard
from weather_dashboard.services.air_quality_service import AirQualityService
from weather_dashboard.services.device_location import (
    DeviceLocator,
    LocationSupport,
    flet_geolocator_factory,
    has_geolocator_package,
    platform_support,
)
from weather_dashboard.services.geocoding_service import GeocodingService
from weather_dashboard.services.http_client import HttpClient, HttpGet
from weather_dashboard.services.preferences import Preferences, SharedPreferencesStore
from weather_dashboard.services.reverse_geocoding_service import ReverseGeocoder
from weather_dashboard.services.weather_cache import WeatherCache
from weather_dashboard.services.weather_service import WeatherService
from weather_dashboard.theme import app_theme

APP_TITLE = "Weather Dashboard"


def configure_page(page: ft.Page) -> None:
 
    page.title = APP_TITLE
   
    page.theme = app_theme(dark=False)
    page.dark_theme = app_theme(dark=True)
    page.padding = 0 
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    page.scroll = ft.ScrollMode.AUTO


def location_support_for(page: ft.Page) -> LocationSupport:

    platform = getattr(page.platform, "value", page.platform)
    return platform_support(platform if isinstance(platform, str) else None, page.web is True,
                            has_geolocator_package())


def reduced_motion_check(page: ft.Page) -> Callable[[], Awaitable[bool]]:


    async def check() -> bool:
        service = ft.SemanticsService()
        if service not in page.services:
            page.services.append(service)
        features = await service.get_accessibility_features()
        return bool(features.disable_animations or features.reduce_motion)

    return check


def create_dashboard(
    page: ft.Page,
    *,
    http_get: HttpGet | None = None,
    prefs: Preferences | None = None,
) -> WeatherDashboard:

    client = HttpClient() if http_get is None else HttpClient(http_get)
    geocoder = GeocodingService(client)
    weather = WeatherService(client, geocoder)
    air_quality = AirQualityService(client)

    city_cache = WeatherCache(weather.fetch_for_place)

    support = location_support_for(page)
    locator = DeviceLocator(flet_geolocator_factory(page), support)
    reverse = ReverseGeocoder(client)

    configure_page(page)
    dashboard = WeatherDashboard(
        page,
        fetch=weather.fetch,
        prefs=prefs or SharedPreferencesStore(page),
        fetch_air=air_quality.fetch,
        find_places=geocoder.search,
        city_source=city_cache,
        geocode=geocoder.geocode,
        locate=locator.locate,
        name_place=reverse.place_at,
        location_support=support,
        open_location_settings=locator.open_settings,
        reduced_motion=reduced_motion_check(page),
    )
    page.add(dashboard.root)
    return dashboard


async def main(page: ft.Page) -> None:
    await create_dashboard(page).start()


if __name__ == "__main__":
    logging_config.configure()
    ft.run(main, assets_dir=str(ASSETS_DIR))
