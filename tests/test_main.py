"""The composition root: real services wired together, with only HTTP faked."""

import importlib
import sys
import unittest
from unittest import mock

import flet as ft

from fixtures import PLACE_JSON, PROJECT_DIR, FakeResponse, make_air_payload, make_payload
from weather_dashboard.config import AIR_QUALITY_URL, ASSETS_DIR, FORECAST_URL, GEOCODE_URL
from weather_dashboard.dashboard import WeatherDashboard
from weather_dashboard.services.air_quality_service import AirQualityService
from weather_dashboard.services.geocoding_service import GeocodingService
from weather_dashboard.services.preferences import MemoryPreferences, SharedPreferencesStore
from weather_dashboard.services.weather_cache import WeatherCache
from weather_dashboard.services.weather_service import WeatherService

ROUTES = {
    GEOCODE_URL: lambda: FakeResponse({"results": [PLACE_JSON]}),
    FORECAST_URL: lambda: FakeResponse(make_payload()),
    AIR_QUALITY_URL: lambda: FakeResponse(make_air_payload()),
}


def fake_get(url, *, params, timeout):
    return ROUTES[url]()


def make_page(width=1200):
    page = mock.MagicMock()
    page.width = width
    return page


def import_main():
    sys.modules.pop("main", None)
    with mock.patch.object(ft, "run") as run:
        module = importlib.import_module("main")
    return module, run


class EntryPointTests(unittest.TestCase):
    def test_importing_main_does_not_start_the_app(self):
        _, run = import_main()
        run.assert_not_called()

    def test_assets_path_does_not_depend_on_the_working_directory(self):
        self.assertTrue(ASSETS_DIR.is_absolute())
        self.assertEqual(ASSETS_DIR, PROJECT_DIR / "assets")
        self.assertTrue(ASSETS_DIR.is_dir())


class CompositionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.main, _ = import_main()

    def test_page_settings(self):
        page = make_page()
        self.main.configure_page(page)
        self.assertEqual(page.title, "Weather Dashboard")
        self.assertEqual(page.theme.color_scheme.surface, "#EEF2F8")  # hand-tuned light scheme
        self.assertEqual(page.dark_theme.color_scheme.surface, "#0A0F1C")
        self.assertEqual(page.padding, 0)

    def test_services_are_wired_into_the_dashboard(self):
        page = make_page()
        dashboard = self.main.create_dashboard(page, http_get=fake_get)
        controller = dashboard.controller
        self.assertIsInstance(dashboard, WeatherDashboard)
        self.assertIsInstance(controller._fetch.__self__, WeatherService)
        self.assertIsInstance(controller._fetch_air.__self__, AirQualityService)
        self.assertIsInstance(controller._search_places.__self__, GeocodingService)
        self.assertIsInstance(dashboard.prefs, SharedPreferencesStore)
        page.add.assert_called_once_with(dashboard.root)

    def test_favourites_and_comparison_share_one_cache(self):
        dashboard = self.main.create_dashboard(make_page(), http_get=fake_get)
        self.assertIsInstance(dashboard.city_source, WeatherCache)
        self.assertIs(dashboard.city_loader._source, dashboard.city_source)
        self.assertIsInstance(dashboard.comparison._geocode.__self__, GeocodingService)

    async def test_comparison_end_to_end_with_fake_http(self):
        calls = []

        def counting_get(url, *, params, timeout):
            calls.append(url)
            return fake_get(url, params=params, timeout=timeout)

        dashboard = self.main.create_dashboard(make_page(), http_get=counting_get, prefs=MemoryPreferences())
        await dashboard.start()
        await dashboard.on_toggle_favorite(None)
        before = calls.count(FORECAST_URL)
        await dashboard.on_open_comparison(None)
        await dashboard.on_compare_add("Durban, again")  # geocodes to the same place
        self.assertIn("already", dashboard.comparison.message)
        self.assertEqual(calls.count(FORECAST_URL), before)  # everything came from the cache

    async def test_end_to_end_with_fake_http(self):
        page = make_page()
        dashboard = self.main.create_dashboard(page, http_get=fake_get, prefs=MemoryPreferences())
        await dashboard.start()
        self.assertTrue(dashboard.current_weather.control.visible)
        self.assertEqual(dashboard.current_weather.temp.value, "22°C")
        self.assertEqual(dashboard.current_weather.city.value, "Durban, South Africa")
        self.assertTrue(dashboard.stats.tiles["aqi"].visible)  # air quality arrived too
        self.assertEqual(dashboard.stats.values["aqi"].value, "42")
        self.assertFalse(dashboard.banner.control.visible)

    async def test_network_failure_end_to_end(self):
        import requests

        def offline(url, *, params, timeout):
            raise requests.exceptions.ConnectionError()

        dashboard = self.main.create_dashboard(make_page(), http_get=offline, prefs=MemoryPreferences())
        dashboard.controller._fetch.__self__._client.retry_delay = 0
        await dashboard.start()
        self.assertTrue(dashboard.banner.control.visible)
        self.assertTrue(dashboard.banner.retry.visible)
        self.assertIn("No internet", dashboard.banner.text.value)


if __name__ == "__main__":
    unittest.main()
