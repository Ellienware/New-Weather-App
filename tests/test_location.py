"""Device location: coordinates, platform support, the permission/position flow
and every way it can fail, reverse geocoding, weather by coordinates, and the
privacy rules (asked only on user action, rounded, never stored)."""

import asyncio
import json
import math
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest import mock

import requests

from fixtures import FakeResponse, make_forecast, make_payload, place_for
from weather_dashboard.config import (
    APP_USER_AGENT,
    CURRENT_LOCATION_NAME,
    PREF_LOCATION_CONSENT,
    PREF_LOCATION_ENABLED,
    REVERSE_GEOCODE_URL,
)
from weather_dashboard.controllers.weather_controller import ERROR, LOADING, READY, WeatherController
from weather_dashboard.errors import (
    WEB_LOCATION_BLOCKED_MESSAGE,
    WEB_LOCATION_HINT,
    ErrorKind,
    WeatherError,
    location_error,
)
from weather_dashboard.models import Coordinates, Place
from weather_dashboard.services.device_location import (
    DeviceLocator,
    LocationSupport,
    _classify,
    platform_support,
)
from weather_dashboard.services.http_client import HttpClient
from weather_dashboard.services.parsers import parse_reverse_place, parse_weather_data
from weather_dashboard.services.preferences import MemoryPreferences
from weather_dashboard.services.reverse_geocoding_service import ReverseGeocoder
from weather_dashboard.services.weather_service import WeatherService

PRECISE = (-33.924869, 18.424055)  # Cape Town, as a phone would report it
ROUNDED = Coordinates(-33.92, 18.42)
NATIVE = LocationSupport(True, "native", can_open_settings=True)
WEB = LocationSupport(True, "web", web=True)


class FakeGeolocator:
    """Records every call; answers as configured."""

    def __init__(self, status="whileInUse", requested="whileInUse", service=True,
                 position=PRECISE, error=None, delay=0.0):
        self.status, self.requested, self.service = status, requested, service
        self.position, self.error, self.delay = position, error, delay
        self.calls = []

    async def is_location_service_enabled(self):
        self.calls.append("service")
        return self.service

    async def get_permission_status(self):
        self.calls.append("status")
        return self.status

    async def request_permission(self):
        self.calls.append("request")
        return self.requested

    async def get_current_position(self, configuration=None):
        self.calls.append("position")
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        if self.position is None:
            return mock.Mock(latitude=None, longitude=None)
        return mock.Mock(latitude=self.position[0], longitude=self.position[1])

    async def open_app_settings(self):
        self.calls.append("app_settings")
        return True

    async def open_location_settings(self):
        self.calls.append("location_settings")
        return True


def locator(geo, support=NATIVE, **kwargs):
    return DeviceLocator(lambda: geo, support, **kwargs)


class CoordinatesTests(unittest.TestCase):
    def test_rounded_to_about_a_kilometre(self):
        self.assertEqual(Coordinates.approximate(*PRECISE), ROUNDED)
        self.assertEqual(Coordinates.approximate(51.507351, -0.127758, decimals=1), Coordinates(51.5, -0.1))

    def test_rejects_anything_that_is_not_a_position(self):
        for lat, lon in ((None, 1), (math.nan, 1), (1, math.inf), (True, 1), (91, 0), (0, 181), ("1", 2)):
            with self.subTest(lat=lat, lon=lon), self.assertRaises(ValueError):
                Coordinates.approximate(lat, lon)


class PlatformSupportTests(unittest.TestCase):
    def test_matrix(self):
        self.assertTrue(platform_support("linux", web=True).supported)  # a browser, wherever it runs
        self.assertTrue(platform_support(None, web=True).web)
        for platform in ("android", "ios", "macos", "windows"):
            with self.subTest(platform=platform):
                support = platform_support(platform, web=False)
                self.assertTrue(support.supported and support.can_open_settings)
        linux = platform_support("linux", web=False)
        self.assertFalse(linux.supported)
        self.assertIn("Linux", linux.explanation)
        self.assertIn("Search", linux.explanation)  # always the fallback
        self.assertFalse(platform_support("fuchsia", web=False).supported)
        self.assertFalse(platform_support("android", web=False, has_package=False).supported)


class DeviceLocatorTests(unittest.IsolatedAsyncioTestCase):
    async def assertLocationError(self, geo, kind, support=NATIVE, **kwargs):
        with self.assertRaises(WeatherError) as caught:
            await locator(geo, support, **kwargs).locate()
        self.assertEqual(caught.exception.kind, kind)
        return caught.exception

    async def test_already_allowed(self):
        geo = FakeGeolocator()
        self.assertEqual(await locator(geo).locate(), ROUNDED)
        self.assertEqual(geo.calls, ["service", "status", "position"])  # no prompt needed

    async def test_asks_once_when_not_decided_yet(self):
        geo = FakeGeolocator(status="denied", requested="whileInUse")
        self.assertEqual(await locator(geo).locate(), ROUNDED)
        self.assertEqual(geo.calls.count("request"), 1)

    async def test_user_says_no(self):
        geo = FakeGeolocator(status="denied", requested="denied")
        error = await self.assertLocationError(geo, ErrorKind.LOCATION_DENIED)
        self.assertTrue(error.retryable)  # pressing the button again may ask again
        self.assertIn("Search for a city", str(error))
        self.assertNotIn("position", geo.calls)

    async def test_denied_for_good_is_never_asked_again(self):
        geo = FakeGeolocator(status="deniedForever")
        error = await self.assertLocationError(geo, ErrorKind.LOCATION_BLOCKED)
        self.assertNotIn("request", geo.calls)
        self.assertFalse(error.retryable)
        geo = FakeGeolocator(status="denied", requested="deniedForever")
        await self.assertLocationError(geo, ErrorKind.LOCATION_BLOCKED)

    async def test_location_services_off(self):
        geo = FakeGeolocator(service=False)
        await self.assertLocationError(geo, ErrorKind.LOCATION_OFF)
        self.assertEqual(geo.calls, ["service"])  # no permission prompt for nothing

    async def test_position_timeout(self):
        geo = FakeGeolocator(delay=1)
        error = await self.assertLocationError(geo, ErrorKind.LOCATION_TIMEOUT, position_timeout=0.01)
        self.assertIn("took too long", str(error))

    async def test_no_usable_position(self):
        await self.assertLocationError(FakeGeolocator(position=None), ErrorKind.LOCATION_UNAVAILABLE)
        await self.assertLocationError(FakeGeolocator(position=(math.nan, 0)), ErrorKind.LOCATION_UNAVAILABLE)

    async def test_platform_errors_are_translated(self):
        cases = {
            "User denied Geolocation": ErrorKind.LOCATION_DENIED,
            "MissingPluginException(No implementation found)": ErrorKind.LOCATION_UNSUPPORTED,
            "get_current_position is not supported on web": ErrorKind.LOCATION_UNSUPPORTED,
            "Location request timed out.": ErrorKind.LOCATION_TIMEOUT,
            "kCLErrorDomain error 0": ErrorKind.LOCATION_UNAVAILABLE,
        }
        for message, kind in cases.items():
            with self.subTest(message=message):
                await self.assertLocationError(FakeGeolocator(error=RuntimeError(message)), kind)
        self.assertEqual(_classify(asyncio.TimeoutError()), ErrorKind.LOCATION_TIMEOUT)

    async def test_unsupported_platform_never_touches_the_device(self):
        made = []
        unsupported = DeviceLocator(lambda: made.append(1), LocationSupport(False, "no"))
        with self.assertRaises(WeatherError) as caught:
            await unsupported.locate()
        self.assertEqual(caught.exception.kind, ErrorKind.LOCATION_UNSUPPORTED)
        self.assertEqual(made, [])

    async def test_geolocator_is_created_on_first_use_only(self):
        made = []

        def make():
            made.append(1)
            return FakeGeolocator()

        device = DeviceLocator(make, NATIVE)
        self.assertEqual(made, [])
        await device.locate()
        await device.locate()
        self.assertEqual(made, [1])

    async def test_web(self):
        geo = FakeGeolocator(status="unableToDetermine", requested="unableToDetermine")
        self.assertEqual(await locator(geo, WEB).locate(), ROUNDED)  # the browser prompts itself
        self.assertNotIn("service", geo.calls)  # browsers have no such switch
        denied = await self.assertLocationError(FakeGeolocator(status="denied", requested="denied"),
                                                ErrorKind.LOCATION_DENIED, WEB)
        self.assertTrue(str(denied).endswith(WEB_LOCATION_HINT))
        blocked = await self.assertLocationError(FakeGeolocator(status="deniedForever"),
                                                 ErrorKind.LOCATION_BLOCKED, WEB)
        self.assertEqual(str(blocked), WEB_LOCATION_BLOCKED_MESSAGE)

    async def test_enum_statuses_from_flet_work_too(self):
        status = mock.Mock(value="deniedForever")
        await self.assertLocationError(FakeGeolocator(status=status), ErrorKind.LOCATION_BLOCKED)

    async def test_open_settings(self):
        geo = FakeGeolocator()
        device = locator(geo)
        self.assertTrue(await device.open_settings(ErrorKind.LOCATION_OFF))
        self.assertTrue(await device.open_settings(ErrorKind.LOCATION_BLOCKED))
        self.assertEqual(geo.calls, ["location_settings", "app_settings"])
        self.assertFalse(await locator(FakeGeolocator(), WEB).open_settings(ErrorKind.LOCATION_BLOCKED))


NOMINATIM = {
    "lat": "-33.9258400", "lon": "18.4232200",  # the town's centre, not the user
    "address": {"city": "Cape Town", "state": "Western Cape", "country": "South Africa"},
}


class ReverseGeocodingTests(unittest.TestCase):
    def test_request_and_answer(self):
        get = mock.Mock(return_value=FakeResponse(NOMINATIM))
        place = ReverseGeocoder(HttpClient(get)).place_at(ROUNDED)
        self.assertEqual(place, Place("Cape Town", "South Africa", -33.92, 18.42, "Western Cape"))
        (url,), kwargs = get.call_args
        self.assertEqual(url, REVERSE_GEOCODE_URL)
        self.assertEqual((kwargs["params"]["lat"], kwargs["params"]["lon"]), (-33.92, 18.42))
        self.assertEqual(kwargs["params"]["zoom"], 10)  # city level, no street address
        self.assertEqual(kwargs["headers"], {"User-Agent": APP_USER_AGENT})

    def test_names_from_any_settlement_level(self):
        for address, name, region in (
            ({"town": "Stellenbosch", "province": "Western Cape", "country": "South Africa"},
             "Stellenbosch", "Western Cape"),
            ({"village": "Hogsback", "country": "South Africa"}, "Hogsback", ""),
            ({"state": "Northern Cape", "country": "South Africa"}, "Northern Cape", ""),
        ):
            with self.subTest(name=name):
                place = parse_reverse_place({"address": address}, ROUNDED)
                self.assertEqual((place.name, place.admin1, place.country), (name, region, "South Africa"))

    def test_nameless_spots(self):
        nameless = ({"error": "Unable to geocode"}, {"address": {}}, {"address": {"country": "X"}}, [], None)
        for data in nameless:
            with self.subTest(data=data):
                self.assertIsNone(parse_reverse_place(data, ROUNDED))
        get = mock.Mock(return_value=FakeResponse({"error": "Unable to geocode"}))
        with self.assertRaises(WeatherError) as caught:
            ReverseGeocoder(HttpClient(get)).place_at(ROUNDED)
        self.assertEqual(caught.exception.kind, ErrorKind.NOT_FOUND)

    def test_network_errors(self):
        get = mock.Mock(side_effect=requests.exceptions.ConnectionError())
        with self.assertRaises(WeatherError) as caught:
            ReverseGeocoder(HttpClient(get, retry_delay=0)).place_at(ROUNDED)
        self.assertEqual(caught.exception.kind, ErrorKind.NETWORK)

    def test_headers_are_only_sent_when_given(self):
        def strict_get(url, *, params, timeout):  # an HTTP function without headers support
            return FakeResponse({"ok": True})

        self.assertEqual(HttpClient(strict_get).get_json("https://x", {}), {"ok": True})


class CoordinateWeatherTests(unittest.TestCase):
    def test_forecast_is_fetched_for_the_coordinates(self):
        get = mock.Mock(return_value=FakeResponse(make_payload()))
        place = Place("Cape Town", "South Africa", ROUNDED.latitude, ROUNDED.longitude)
        data = WeatherService(HttpClient(get), geocoder=mock.Mock()).fetch(place)
        params = get.call_args.kwargs["params"]
        self.assertEqual((params["latitude"], params["longitude"]), (-33.92, 18.42))
        self.assertEqual(data.place, place)


# ---- Controller ---------------------------------------------------------------------------------
class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


class LocationControllerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.prefs = MemoryPreferences()
        self.clock = Clock()
        self.fetched = []
        self.located = 0
        self.named = []
        self.locate_error = None
        self.name_error = None

    def fetch(self, target):
        self.fetched.append(target)
        if isinstance(target, Place):
            return replace(parse_weather_data(target, make_payload()), fetched_at=self.clock())
        return replace(make_forecast(target), fetched_at=self.clock())

    async def locate(self):
        self.located += 1
        if self.locate_error:
            raise self.locate_error
        return Coordinates.approximate(*PRECISE)

    def name_place(self, at):
        self.named.append(at)
        if self.name_error:
            raise self.name_error
        return Place("Cape Town", "South Africa", -33.93, 18.42, "Western Cape")  # geocoder's own spot

    def make(self, locate=True):
        return WeatherController(
            fetch=self.fetch, prefs=self.prefs, clock=self.clock,
            locate=self.locate if locate else None, name_place=self.name_place,
        )

    async def started(self):
        controller = self.make()
        await controller.restore()
        await controller.load_initial()  # Durban, as saved / default
        return controller

    async def test_start_up_never_asks_for_the_location(self):
        await self.started()
        self.assertEqual(self.located, 0)

    async def test_weather_for_the_current_location(self):
        controller = await self.started()
        self.fetched.clear()
        await controller.use_current_location()
        state = controller.state
        self.assertEqual(state.status, READY)
        self.assertTrue(state.on_device_location)
        self.assertFalse(state.locating)
        self.assertEqual(self.named, [ROUNDED])
        place = self.fetched[0]
        self.assertEqual((place.latitude, place.longitude), (-33.92, 18.42))  # the user's spot
        self.assertEqual(state.forecast.place.full_label, "Cape Town, Western Cape, South Africa")
        self.assertEqual(state.city, "Cape Town")

    async def test_the_location_is_never_written_to_storage(self):
        controller = await self.started()
        before = dict(self.prefs._data)
        recents = controller.state.recents
        await controller.use_current_location()
        await controller.refresh()
        self.assertEqual(self.prefs._data, before)  # no place, city, recents or saved forecast
        self.assertEqual(controller.state.recents, recents)
        self.assertNotIn("18.424", json.dumps(self.prefs._data))
        self.assertNotIn("Cape Town", json.dumps(self.prefs._data))

    async def test_starring_it_is_the_users_choice_and_stores_only_the_rounded_spot(self):
        controller = await self.started()
        await controller.use_current_location()
        await controller.toggle_favorite()
        saved = json.loads(self.prefs._data["favorites"])
        self.assertEqual((saved[0]["latitude"], saved[0]["longitude"]), (-33.92, 18.42))

    async def test_no_place_name_still_shows_the_weather(self):
        self.name_error = WeatherError("No place name", ErrorKind.NOT_FOUND)
        controller = await self.started()
        await controller.use_current_location()
        self.assertEqual(controller.state.status, READY)
        self.assertEqual(controller.state.forecast.place.name, CURRENT_LOCATION_NAME)
        self.name_error = RuntimeError("bug")
        await controller.use_current_location()
        self.assertEqual(controller.state.forecast.place.name, CURRENT_LOCATION_NAME)

    async def test_each_failure_keeps_the_city_on_screen(self):
        for kind in (ErrorKind.LOCATION_DENIED, ErrorKind.LOCATION_BLOCKED, ErrorKind.LOCATION_OFF,
                     ErrorKind.LOCATION_UNAVAILABLE, ErrorKind.LOCATION_TIMEOUT,
                     ErrorKind.LOCATION_UNSUPPORTED):
            with self.subTest(kind=kind):
                self.locate_error = location_error(kind)
                controller = await self.started()
                self.fetched.clear()
                await controller.use_current_location()
                state = controller.state
                self.assertEqual((state.status, state.error.kind), (ERROR, kind))
                self.assertEqual(state.forecast.place.name, "Durban")  # still useful
                self.assertFalse(state.locating or state.on_device_location)
                self.assertEqual(self.fetched, [])  # no weather request without a position
                self.assertIn("search for a city", str(state.error).lower())

    async def test_unexpected_errors_become_unavailable(self):
        self.locate_error = RuntimeError("boom")
        controller = await self.started()
        with self.assertLogs("weather_dashboard.controllers.weather_controller", "ERROR"):
            await controller.use_current_location()
        self.assertEqual(controller.state.error.kind, ErrorKind.LOCATION_UNAVAILABLE)

    async def test_no_device_support(self):
        controller = self.make(locate=False)
        await controller.restore()
        self.assertFalse(controller.can_locate)
        await controller.use_current_location()
        self.assertEqual(controller.state.error.kind, ErrorKind.LOCATION_UNSUPPORTED)

    async def test_background_work_never_asks_for_the_location(self):
        self.locate_error = location_error(ErrorKind.LOCATION_TIMEOUT)
        controller = await self.started()
        await controller.use_current_location()
        for _ in range(4):  # an hour of ticks
            self.clock.now += timedelta(minutes=15)
            await controller.auto_refresh()
        self.assertEqual(self.located, 1)

    async def test_auto_refresh_of_the_current_location_reuses_the_position(self):
        controller = await self.started()
        await controller.use_current_location()
        self.fetched.clear()
        self.clock.now += timedelta(minutes=16)
        self.assertTrue(await controller.auto_refresh())
        self.assertEqual(self.located, 1)
        self.assertEqual(self.fetched[0].key, "-33.92,18.42")
        self.assertTrue(controller.state.on_device_location)

    async def test_retry_button_asks_again_because_the_user_pressed_it(self):
        self.locate_error = location_error(ErrorKind.LOCATION_DENIED)
        controller = await self.started()
        await controller.use_current_location()
        self.locate_error = None
        await controller.retry()
        self.assertEqual(self.located, 2)
        self.assertTrue(controller.state.on_device_location)

    async def test_weather_failure_after_locating_retries_the_weather_only(self):
        controller = await self.started()
        original = self.fetch

        def offline(target):
            raise WeatherError("No internet connection.", ErrorKind.NETWORK)

        self.fetch = offline
        controller._fetch = offline
        await controller.use_current_location()
        self.assertEqual(controller.state.error.kind, ErrorKind.NETWORK)
        controller._fetch = original
        await controller.retry()
        self.assertEqual(self.located, 1)
        self.assertTrue(controller.state.on_device_location)

    async def test_one_request_at_a_time(self):
        gate = asyncio.Event()

        async def slow():
            self.located += 1
            await gate.wait()
            return ROUNDED

        controller = await self.started()
        controller._locate = slow
        first = asyncio.create_task(controller.use_current_location())
        await asyncio.sleep(0)
        self.assertTrue(controller.state.locating)
        self.assertEqual(controller.state.status, LOADING)
        await controller.use_current_location()  # a second press while asking
        gate.set()
        await first
        self.assertEqual(self.located, 1)

    async def test_a_search_while_locating_wins(self):
        gate = asyncio.Event()

        async def slow():
            await gate.wait()
            return ROUNDED

        controller = await self.started()
        controller._locate = slow
        locating = asyncio.create_task(controller.use_current_location())
        await asyncio.sleep(0)
        await controller.search("Tokyo")
        gate.set()
        await locating
        self.assertEqual(controller.state.forecast.place.name, "Tokyo")
        self.assertFalse(controller.state.on_device_location or controller.state.locating)

    async def test_switching_location_off(self):
        controller = await self.started()
        await controller.give_location_consent()
        await controller.set_location_enabled(False)
        saved = (await self.prefs.get(PREF_LOCATION_ENABLED), await self.prefs.get(PREF_LOCATION_CONSENT))
        self.assertEqual(saved, (False, False))
        await controller.use_current_location()
        self.assertEqual(controller.state.error.kind, ErrorKind.LOCATION_DISABLED)
        self.assertEqual(self.located, 0)
        again = self.make()
        await again.restore()
        self.assertFalse(again.state.location_enabled)
        self.assertFalse(again.state.location_consent)

    async def test_restore_tolerates_odd_saved_values(self):
        self.prefs = MemoryPreferences({PREF_LOCATION_ENABLED: "yes", PREF_LOCATION_CONSENT: "true"})
        controller = self.make()
        await controller.restore()
        self.assertTrue(controller.state.location_enabled)  # only an explicit False turns it off
        self.assertFalse(controller.state.location_consent)  # only an explicit True counts

    async def test_choosing_a_city_afterwards_is_remembered_normally(self):
        controller = await self.started()
        await controller.use_current_location()
        await controller.open_place(place_for("Tokyo"))
        self.assertFalse(controller.state.on_device_location)
        self.assertIn("Tokyo", self.prefs._data["city"])


if __name__ == "__main__":
    unittest.main()
