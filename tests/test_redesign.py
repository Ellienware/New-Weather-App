"""The redesigned screen: layouts per screen size, the favourites drawer,
keyboard shortcuts, confirmations, loading states, hover and accessibility."""

import asyncio
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import flet as ft
from test_dashboard import fetch_any, key, make_app

from fixtures import make_forecast
from weather_dashboard import theme
from weather_dashboard.components.loading_skeleton import LoadingSkeleton
from weather_dashboard.components.shared import HOVER_KEY, hoverable
from weather_dashboard.errors import ErrorKind, WeatherError
from weather_dashboard.services.preferences import MemoryPreferences

PHONE, TABLET, DESKTOP = 390, 820, 1440


class ResponsiveLayoutTests(unittest.IsolatedAsyncioTestCase):
    async def test_phone(self):
        app = make_app(width=PHONE)
        await app.start()
        bar = app.top_bar
        self.assertEqual(bar.mode, theme.MOBILE)
        self.assertEqual(len(bar.control.controls), 2)  # brand + actions, then search
        first_row = bar.control.controls[0].controls[1].controls
        self.assertEqual(first_row, [app.refresh_button, app.favorites_button, bar.menu])
        self.assertTrue(app.search_bar.icon_button.visible)  # 48 px icon button
        self.assertFalse(app.search_bar.button.visible)
        self.assertFalse(bar.tagline.visible)
        self.assertEqual(app.chips.control.scroll, ft.ScrollMode.AUTO)  # one sideways row
        self.assertFalse(app.chips.control.wrap)
        self.assertFalse(app.current_weather._wide)
        self.assertEqual(app.stats.columns, 2)
        self.assertEqual(app.root.width, PHONE)  # content + margins = the screen: no overflow
        order = app.main.controls
        self.assertEqual(order, [app.skeleton.control, app.current_weather.control, app.hourly_box,
                                 app.right, app.air.control, app.charts.control])
        self.assertEqual(app.right.controls, [app.stats_card, app.daily.control])

    async def test_tablet(self):
        app = make_app(width=TABLET)
        await app.start()
        self.assertEqual(app.top_bar.mode, theme.TABLET)
        actions = app.top_bar.control.controls[0].controls[1].controls
        self.assertEqual(actions, app.top_bar.actions)  # everything in view
        self.assertIs(app.top_bar.control.controls[1], app.search_bar.control)  # full-width search
        self.assertTrue(app.search_bar.button.visible)
        self.assertTrue(app.current_weather._wide)
        self.assertEqual(app.stats.columns, 3)
        self.assertEqual(len(app.stats.control.controls), 4)  # 12 tiles in rows of 3

    async def test_desktop(self):
        app = make_app(width=DESKTOP)
        await app.start()
        self.assertEqual(len(app.top_bar.control.controls), 1)  # one row
        self.assertIsInstance(app.body, ft.Row)
        main, side = app.body.controls
        self.assertIs(main.content, app.main)
        self.assertEqual(side.width, theme.SIDE_MAX)
        self.assertEqual(app.right.controls, [app.daily.control, app.stats_card])
        self.assertEqual(app.main.controls, [app.skeleton.control, app.current_weather.control,
                                             app.hourly_box, app.air.control, app.charts.control])
        self.assertTrue(app.current_weather._wide)
        self.assertEqual(app.stats.columns, 2)

    async def test_resizing_recomposes_everything(self):
        app = make_app(width=DESKTOP)
        await app.start()
        app.page.width = PHONE
        app.on_resize(None)
        self.assertEqual(app.top_bar.mode, theme.MOBILE)
        self.assertIs(app.body, app.main)
        self.assertFalse(app.current_weather._wide)
        app.page.width = 1200
        app.on_resize(None)
        self.assertEqual(app.body.controls[1].width, theme.compute_layout(1200).side_width)

    async def test_hidden_air_quality_does_not_leave_a_gap(self):
        app = make_app(width=PHONE)  # fetch_air=None: no air-quality tile
        await app.start()
        rows = app.stats.control.controls
        self.assertEqual(len(rows), 6)  # 11 tiles in rows of 2
        self.assertEqual(len(rows[-1].controls), 2)  # padded so the last tile keeps its width
        self.assertFalse(app.stats.tiles["aqi"].visible)


class FavouritesDrawerTests(unittest.IsolatedAsyncioTestCase):
    async def test_drawer_opens_and_a_card_opens_the_city(self):
        app = make_app()
        await app.start()
        await app.controller.add_favorite(make_forecast("Tokyo").place)
        self.assertIs(app.page.end_drawer, app.drawer)
        await app.favorites_button.on_click(None)
        app.page.show_end_drawer.assert_awaited_once()
        self.assertTrue(app._favorites_open)
        self.assertEqual(app.drawer.width, 400 if app.page.width >= 440 else app.page.width - 40)
        await app.favorites_panel.list.controls[0].on_click(None)
        app.page.close_end_drawer.assert_awaited_once()
        self.assertEqual(app.controller.state.forecast.place.name, "Tokyo")

    async def test_escape_closes_the_drawer_and_dismiss_is_tracked(self):
        app = make_app()
        await app.start()
        await app.on_key(key("F", alt=True))  # Alt+F opens it
        self.assertTrue(app._favorites_open)
        await app.on_key(key("Escape"))
        app.page.close_end_drawer.assert_awaited_once()
        await app.on_open_favorites(None)
        await app.on_favorites_dismissed(None)
        self.assertFalse(app._favorites_open)

    async def test_compare_from_the_drawer_closes_it_first(self):
        app = make_app()
        await app.start()
        await app.on_open_favorites(None)
        await app.favorites_panel.compare_button.on_click(None)
        app.page.close_end_drawer.assert_awaited_once()
        app.page.show_dialog.assert_called_with(app.comparison_dialog.control)

    async def test_empty_drawer_explains_what_to_do(self):
        app = make_app()
        await app.start()
        self.assertTrue(app.favorites_panel.empty.visible)
        text = app.favorites_panel.empty.content.controls[1].value
        self.assertIn("star", text)
        self.assertNotIn("☆", text)  # a glyph web fonts may not have


class ShortcutTests(unittest.IsolatedAsyncioTestCase):
    async def test_alt_shortcuts(self):
        prefs = MemoryPreferences()
        app = make_app(prefs=prefs)
        await app.start()
        await app.on_key(key("c", alt=True))
        app.page.show_dialog.assert_called_with(app.comparison_dialog.control)
        await app.on_key(key("U", alt=True))
        self.assertEqual(app.units_button.content, "°F")
        await app.on_key(key("T", alt=True))
        self.assertEqual(await prefs.get("theme"), "light")
        await app.on_key(key("S", alt=True))
        app.page.show_dialog.assert_called_with(app.unit_settings.control)

    async def test_letters_without_alt_are_typing(self):
        app = make_app()
        await app.start()
        await app.on_key(key("T"))
        self.assertEqual(app._theme, theme.DARK)

    async def test_ctrl_k_focuses_search(self):
        app = make_app()
        await app.start()
        app.search_bar.field.focus = mock.AsyncMock()
        await app.on_key(key("k", ctrl=True))
        app.search_bar.field.focus.assert_awaited_once()


class FeedbackTests(unittest.IsolatedAsyncioTestCase):
    def snack_texts(self, app):
        return [c.args[0].content.controls[1].value for c in app.page.show_dialog.call_args_list
                if isinstance(c.args[0], ft.SnackBar)]

    async def test_confirmations(self):
        app = make_app(width=DESKTOP)
        await app.start()
        await app.on_refresh(None)
        await app.on_toggle_units(None)
        await app.on_toggle_theme(None)
        await app.on_toggle_favorite(None)
        await app.on_remove_favorite(app.controller.state.favorites[0])
        self.assertEqual(self.snack_texts(app), [
            "Weather updated",
            "Imperial units: °F, mph, in, inHg, mi",
            "Light theme",
            "Saved Durban to favourites",
            "Removed Durban from favourites",
        ])
        snack = app.page.show_dialog.call_args.args[0]
        self.assertEqual(snack.behavior, ft.SnackBarBehavior.FLOATING)
        self.assertEqual(snack.width, 420)

    async def test_failed_refresh_shows_the_banner_not_a_confirmation(self):
        calls = []

        def flaky(city):
            calls.append(city)
            if len(calls) > 1:
                raise WeatherError("No internet connection.", ErrorKind.NETWORK)
            return make_forecast(city)

        app = make_app(flaky)
        await app.start()
        await app.on_refresh(None)
        self.assertEqual(self.snack_texts(app), [])
        self.assertTrue(app.banner.control.visible)

    async def test_phone_confirmations_use_the_full_width(self):
        app = make_app(width=PHONE)
        await app.start()
        await app.on_refresh(None)
        self.assertIsNone(app.page.show_dialog.call_args.args[0].width)


class LoadingTests(unittest.IsolatedAsyncioTestCase):
    async def test_loading_bar_skeleton_and_busy_search(self):
        release = threading.Event()

        def slow(city):
            release.wait(timeout=5)
            return make_forecast(city)

        app = make_app(slow)
        task = asyncio.create_task(app.start())
        await asyncio.sleep(0.1)
        self.assertTrue(app.loading.visible)
        self.assertIsInstance(app.loading, ft.ProgressBar)
        self.assertIsNone(app.loading.value)  # indeterminate: it animates
        self.assertTrue(app.skeleton.control.visible)
        app.page.run_task.assert_any_call(app.skeleton.pulse)
        self.assertTrue(app.search_bar.button.disabled)
        release.set()
        await task
        self.assertFalse(app.loading.visible)
        self.assertFalse(app.search_bar.button.disabled)
        self.assertFalse(app.skeleton.control.visible)

    async def test_pulse_stops_when_hidden_or_unmounted(self):
        skeleton = LoadingSkeleton()
        await skeleton.pulse()  # hidden: returns at once
        skeleton.control.visible = True
        await skeleton.pulse()  # not on a page: update() fails, the loop ends quietly
        self.assertTrue(skeleton.control.visible)


class AccessibilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_labels_for_screen_readers(self):
        app = make_app()
        await app.start()
        label = app.current_weather.semantics.label
        self.assertIn("Durban", label)
        self.assertIn("22°C", label)
        self.assertIn("Partly cloudy", label)
        hour = app.hourly.row.controls[0]
        self.assertEqual(hour.content.controls[1].semantics_label, "Clear sky")
        self.assertIn("Clear sky", hour.tooltip)
        self.assertTrue(app.banner.control.content.live_region)  # errors are announced
        self.assertEqual(app.loading.semantics_label, "Loading weather")

    async def test_icon_buttons_have_names_and_large_targets(self):
        app = make_app()
        await app.start()
        for button in (app.refresh_button, app.compare_button, app.favorites_button,
                       app.settings_button, app.theme_button, app.current_weather.favorite):
            with self.subTest(button=button.icon):
                self.assertTrue(button.tooltip)
                self.assertGreaterEqual(button.width, theme.TOUCH_TARGET)
                self.assertGreaterEqual(button.height, theme.TOUCH_TARGET)

    async def test_now_is_marked_by_text_not_only_colour(self):
        app = make_app()
        await app.start()
        now, later = app.hourly.row.controls[:2]
        self.assertEqual(now.content.controls[0].value, "Now")
        self.assertEqual(now.bgcolor, ft.Colors.PRIMARY_CONTAINER)
        self.assertNotEqual(later.bgcolor, now.bgcolor)

    async def test_rain_figures_carry_an_icon(self):
        app = make_app()
        await app.start()
        rain = app.hourly.row.controls[0].content.controls[-1].controls
        self.assertEqual(rain[0].icon, ft.Icons.WATER_DROP_ROUNDED)

    async def test_menu_labels_follow_the_settings(self):
        app = make_app(width=PHONE)
        await app.start()
        labels = [item.content for item in app.top_bar.menu_entries]
        self.assertEqual(labels[0], "Switch to imperial units (°F)")
        self.assertEqual(labels[3], "Theme: Dark")
        await app.on_toggle_units(None)
        await app.on_toggle_theme(None)
        labels = [item.content for item in app.top_bar.menu_entries]
        self.assertEqual((labels[0], labels[3]), ("Switch to metric units (°C)", "Theme: Light"))


class HoverTests(unittest.IsolatedAsyncioTestCase):
    async def test_hover_tints_and_restores(self):
        tile = hoverable(ft.Container(bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH))
        tile.update = mock.Mock()
        await tile.on_hover(SimpleNamespace(control=tile, data="true"))
        self.assertEqual(tile.bgcolor, ft.Colors.SURFACE_CONTAINER_HIGHEST)
        await tile.on_hover(SimpleNamespace(control=tile, data=False))
        self.assertEqual(tile.bgcolor, ft.Colors.SURFACE_CONTAINER_HIGH)
        plain = hoverable(ft.Container())
        plain.update = mock.Mock()
        await plain.on_hover(SimpleNamespace(control=plain, data=True))
        self.assertEqual(plain.bgcolor, plain.data[HOVER_KEY][1])

    async def test_interactive_surfaces_have_hover_states(self):
        app = make_app()
        await app.start()
        surfaces = (app.hourly.row.controls[0], app.daily.column.controls[0], app.stats.tiles["pressure"])
        for control in surfaces:
            self.assertIsNotNone(control.on_hover)


class ThemePersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_theme_survives_a_restart_and_paints_everything(self):
        prefs = MemoryPreferences()
        app = make_app(fetch_any, prefs=prefs)
        await app.start()
        await app.on_toggle_theme(None)  # -> light
        again = make_app(fetch_any, prefs=prefs)
        await again.start()
        self.assertEqual(again.page.theme_mode, ft.ThemeMode.LIGHT)
        self.assertEqual(again.page.bgcolor, theme.LIGHT_BG)
        self.assertEqual(again.current_weather.temp.color, theme.HERO_INK)


if __name__ == "__main__":
    unittest.main()
