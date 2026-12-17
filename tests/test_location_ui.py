"""The location UI: button visibility per platform and setting, the explanation
before the first request, progress, error ways out, settings and shortcuts."""

import unittest
from unittest import mock

import flet as ft
from test_dashboard import fetch_any, key, make_page
from test_location import NATIVE, PRECISE, WEB

from fixtures import make_forecast
from weather_dashboard.components.location import BUSY_LABEL, BUTTON_LABEL
from weather_dashboard.config import PREF_LOCATION_CONSENT
from weather_dashboard.dashboard import WeatherDashboard
from weather_dashboard.errors import ErrorKind, WeatherError, location_error
from weather_dashboard.models import Coordinates, Place
from weather_dashboard.services.device_location import LocationSupport, platform_support
from weather_dashboard.services.preferences import MemoryPreferences


class Device:
    def __init__(self, error=None):
        self.calls = 0
        self.error = error
        self.opened = []

    async def locate(self):
        self.calls += 1
        if self.error:
            raise self.error
        return Coordinates.approximate(*PRECISE)

    async def open_settings(self, kind):
        self.opened.append(kind)
        return True


def name_place(at):
    return Place("Cape Town", "South Africa", at.latitude, at.longitude, "Western Cape")


def make_app(device=None, support=NATIVE, prefs=None, consent=True, width=500):
    prefs = prefs or MemoryPreferences({PREF_LOCATION_CONSENT: consent})
    device = device or Device()
    app = WeatherDashboard(
        make_page(width), fetch=fetch_any, prefs=prefs, locate=device.locate, name_place=name_place,
        location_support=support, open_location_settings=device.open_settings,
    )
    app.suggest_delay = 0
    return app, device


class ButtonTests(unittest.IsolatedAsyncioTestCase):
    async def test_shown_where_location_works(self):
        for support in (NATIVE, WEB):
            app, _ = make_app(support=support)
            await app.start()
            self.assertTrue(app.location_button.control.visible)
            self.assertIs(app.chips.control.controls[0], app.location_button.control)  # first chip

    async def test_hidden_where_it_cannot_work_with_the_reason_in_settings(self):
        linux = platform_support("linux", web=False)
        app, device = make_app(support=linux)
        await app.start()
        self.assertFalse(app.location_button.control.visible)
        self.assertTrue(app.location_settings.switch.disabled)
        self.assertIn("Linux", app.location_settings.support.value)
        await app.on_use_location(None)
        await app.on_key(key("L", alt=True))
        self.assertEqual(device.calls, 0)

    async def test_dashboard_without_location_wiring(self):
        app = WeatherDashboard(make_page(), fetch=fetch_any, prefs=MemoryPreferences())
        await app.start()
        self.assertFalse(app.location_button.control.visible)
        self.assertFalse(app.location_support.supported)


class ConsentTests(unittest.IsolatedAsyncioTestCase):
    async def test_explained_before_the_first_request_only(self):
        app, device = make_app(consent=False)
        await app.start()
        await app.location_button.control.on_click(None)
        app.page.show_dialog.assert_called_with(app.location_consent.control)
        self.assertEqual(device.calls, 0)  # nothing asked before the user agrees
        await app.location_consent.allow.on_click(None)
        self.assertEqual(device.calls, 1)
        self.assertTrue(await app.prefs.get(PREF_LOCATION_CONSENT))
        app.page.show_dialog.reset_mock()
        await app.on_use_location(None)
        self.assertEqual(device.calls, 2)
        self.assertNotIn(mock.call(app.location_consent.control), app.page.show_dialog.call_args_list)

    async def test_not_now_and_search_instead(self):
        app, device = make_app(consent=False)
        await app.start()
        await app.on_use_location(None)
        await app.on_location_cancel(None)
        app.search_bar.field.focus = mock.AsyncMock()
        await app.on_use_location(None)
        app.location_consent.control.open = True
        await app.on_location_search_instead(None)
        app.search_bar.field.focus.assert_awaited_once()
        self.assertEqual(device.calls, 0)
        self.assertFalse(await app.prefs.get(PREF_LOCATION_CONSENT))

    async def test_the_explanation_says_why_and_what_happens(self):
        app, _ = make_app(support=platform_support("linux", web=True))
        texts = [c.value for c in app.location_consent.control.content.controls if isinstance(c, ft.Text)]
        body = " ".join(texts)
        self.assertIn("show the weather where you are", body)
        self.assertIn("Browsers", app.location_consent.platform_note.value)


class FlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_success(self):
        app, device = make_app()
        await app.start()
        await app.on_use_location(None)
        self.assertEqual(app.controller.state.forecast.place.name, "Cape Town")
        self.assertTrue(app.current_weather.device.visible)
        self.assertEqual(app.current_weather.pin.icon, ft.Icons.NEAR_ME_ROUNDED)
        self.assertEqual(app.search_bar.value, "Cape Town")
        self.assertIn("Cape Town", app.last_notice)
        self.assertEqual(app.location_button.label.value, BUTTON_LABEL)
        await app.on_pick("Tokyo")
        self.assertFalse(app.current_weather.device.visible)

    async def test_busy_state_while_locating(self):
        app, _ = make_app()
        await app.start()
        state = app.controller.state
        app.render_location(type(state)(**{**state.__dict__, "locating": True}))
        self.assertEqual(app.location_button.label.value, BUSY_LABEL)
        self.assertTrue(app.location_button.control.disabled)
        self.assertTrue(app.location_button.ring.visible)

    async def test_alt_l(self):
        app, device = make_app()
        await app.start()
        await app.on_key(key("l", alt=True))
        self.assertEqual(device.calls, 1)

    async def test_errors_offer_a_way_out(self):
        cases = (
            (NATIVE, ErrorKind.LOCATION_BLOCKED, "Open settings"),
            (NATIVE, ErrorKind.LOCATION_OFF, "Open settings"),
            (WEB, ErrorKind.LOCATION_BLOCKED, "Search instead"),  # browsers: no settings to open
            (NATIVE, ErrorKind.LOCATION_DENIED, "Search instead"),
            (NATIVE, ErrorKind.LOCATION_TIMEOUT, "Search instead"),
            (NATIVE, ErrorKind.LOCATION_UNAVAILABLE, "Search instead"),
        )
        for support, kind, action in cases:
            with self.subTest(kind=kind, web=support.web):
                app, device = make_app(Device(location_error(kind)), support=support)
                await app.start()
                await app.on_use_location(None)
                banner = app.banner
                self.assertTrue(banner.control.visible)
                self.assertEqual(banner.action.content, action)
                self.assertEqual(banner.retry.visible, location_error(kind).retryable)
                self.assertTrue(app.current_weather.control.visible)  # the city is still shown
                if action == "Open settings":
                    await banner.action.on_click(None)
                    self.assertEqual(device.opened, [kind])

    async def test_search_instead_focuses_the_search_box(self):
        app, _ = make_app(Device(location_error(ErrorKind.LOCATION_TIMEOUT)))
        await app.start()
        await app.on_use_location(None)
        app.search_bar.field.focus = mock.AsyncMock()
        await app.banner.action.on_click(None)
        app.search_bar.field.focus.assert_awaited_once()

    async def test_other_errors_have_no_location_action(self):
        def offline(target):
            raise WeatherError("No internet connection.", ErrorKind.NETWORK)

        app, _ = make_app()
        app.controller._fetch = offline
        await app.start()
        self.assertFalse(app.banner.action.visible)

    async def test_tick_never_asks_for_the_location(self):
        app, device = make_app(Device(location_error(ErrorKind.LOCATION_TIMEOUT)))
        await app.start()
        await app.on_use_location(None)
        app.clock = lambda: make_forecast().fetched_at  # irrelevant: ticks only refresh
        for _ in range(3):
            await app.tick()
        self.assertEqual(device.calls, 1)


class SettingsTests(unittest.IsolatedAsyncioTestCase):
    async def test_switching_location_off_and_on(self):
        app, device = make_app()
        await app.start()
        self.assertTrue(app.location_settings.switch.value)
        await app.location_settings.switch.on_change(mock.Mock(control=mock.Mock(value=False)))
        self.assertFalse(app.location_button.control.visible)
        self.assertFalse(app.location_settings.switch.value)
        self.assertIn("off", app.last_notice)
        await app.on_key(key("L", alt=True))
        self.assertEqual(device.calls, 0)
        await app.on_toggle_location(True)
        self.assertTrue(app.location_button.control.visible)
        app.page.show_dialog.reset_mock()
        await app.on_use_location(None)  # consent was reset when it was turned off
        app.page.show_dialog.assert_called_with(app.location_consent.control)

    async def test_settings_dialog_contains_the_location_section(self):
        app, _ = make_app()
        self.assertIn(app.location_settings.control, app.unit_settings.control.content.controls)
        self.assertEqual(app.unit_settings.control.title.value, "Settings")

    async def test_disabled_error_points_to_settings(self):
        app, _ = make_app()
        await app.start()
        await app.controller.set_location_enabled(False)
        await app.controller.use_current_location()
        self.assertEqual(app.banner.action.content, "Settings")


class MainWiringTests(unittest.TestCase):
    def test_platform_is_read_from_the_page(self):
        import importlib
        import sys

        sys.modules.pop("main", None)
        with mock.patch.object(ft, "run"):
            main = importlib.import_module("main")
        page = make_page()
        page.web, page.platform = True, ft.PagePlatform.LINUX
        self.assertTrue(main.location_support_for(page).web)
        page.web = False
        self.assertFalse(main.location_support_for(page).supported)
        page.platform = ft.PagePlatform.ANDROID
        self.assertTrue(main.location_support_for(page).supported)
        page.web = mock.Mock()  # anything but True is not "web"
        page.platform = None
        self.assertFalse(main.location_support_for(page).supported)
        self.assertIsInstance(main.location_support_for(page), LocationSupport)


if __name__ == "__main__":
    unittest.main()
