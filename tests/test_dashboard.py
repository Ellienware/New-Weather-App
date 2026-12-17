"""Headless UI tests: the real Flet controls are built, but the page is a stand-in."""

import asyncio
import json
import math
import threading
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import flet as ft

from fixtures import make_forecast
from weather_dashboard import theme
from weather_dashboard.config import FAVORITES_MAX, QUICK_CITIES
from weather_dashboard.controllers.weather_controller import LOADING
from weather_dashboard.dashboard import WeatherDashboard
from weather_dashboard.errors import ErrorKind, WeatherError
from weather_dashboard.models import AirQuality, Place
from weather_dashboard.services.preferences import MemoryPreferences, SharedPreferencesStore
from weather_dashboard.utils import weather_codes
from weather_dashboard.utils.unit_converter import IMPERIAL_UNITS, METRIC_UNITS


def make_page(width=500):
    page = mock.MagicMock()
    page.width = width
    page.show_end_drawer = mock.AsyncMock()  # async in Flet 1.x
    page.close_end_drawer = mock.AsyncMock()
    return page


def fetch_any(target):
    if isinstance(target, Place):
        return replace(make_forecast(target.name), place=target)
    return make_forecast(target)


def make_app(fetch=None, prefs=None, width=500, fetch_air=None, find_places=None):
    # fetch_air/find_places=None: no air quality / suggestions unless a test asks.
    app = WeatherDashboard(
        make_page(width), fetch=fetch or fetch_any, prefs=prefs or MemoryPreferences(),
        fetch_air=fetch_air, find_places=find_places,
    )
    app.suggest_delay = 0
    return app


def place_chips(chips):
    """The place chips, without leading controls such as the location button."""
    return chips.control.controls[len(chips.leading):]


def chip_labels(chips):
    return [c.label.value for c in place_chips(chips)]


class LayoutRuleTests(unittest.TestCase):
    def test_phones_use_the_full_width_minus_margins(self):
        for width in (320, 375, 390, 430, 639):
            with self.subTest(width=width):
                layout = theme.compute_layout(width)
                self.assertEqual(layout.mode, theme.MOBILE)
                self.assertEqual(layout.content_width + 2 * layout.padding, width)  # no overflow
                shape = (layout.stats_columns, layout.hero_wide, layout.side_width)
                self.assertEqual(shape, (2, False, None))
        self.assertEqual(theme.compute_layout(None).mode, theme.MOBILE)  # unknown: the safe layout
        self.assertEqual(theme.compute_layout(200).content_width, theme.MIN_WIDTH)

    def test_tablets_get_one_centred_column(self):
        layout = theme.compute_layout(820)
        self.assertEqual((layout.mode, layout.content_width, layout.stats_columns), (theme.TABLET, 760, 3))
        self.assertTrue(layout.hero_wide)
        small = theme.compute_layout(640)
        self.assertEqual((small.content_width, small.stats_columns, small.hero_wide), (592, 2, False))

    def test_desktops_get_two_columns(self):
        layout = theme.compute_layout(1440)
        self.assertEqual(layout.mode, theme.DESKTOP)
        self.assertEqual(layout.content_width, theme.DESKTOP_MAX_CONTENT)
        self.assertEqual(layout.main_width + theme.COLUMN_GAP + layout.side_width, layout.content_width)
        self.assertEqual(layout.side_width, theme.SIDE_MAX)
        narrow = theme.compute_layout(1100)
        self.assertEqual(narrow.side_width, theme.SIDE_MIN + 13)  # 36 % of 1036
        self.assertGreater(narrow.main_width, 600)


class ChartGeometryTests(unittest.TestCase):
    def test_sparkline_scales_to_the_box_and_centres_on_tiles(self):
        pts = theme.sparkline_points([10, 20, 15], step=76, height=44, pad=6)
        self.assertEqual([p[0] for p in pts], [33, 109, 185])
        self.assertEqual(pts[1][1], 6)  # warmest at the top
        self.assertEqual(pts[0][1], 38)  # coldest at the bottom
        self.assertEqual(pts[2][1], 22)

    def test_sparkline_gaps_and_flat_series(self):
        self.assertEqual(theme.sparkline_points([5, None, 5], height=40)[1], None)
        self.assertEqual({p[1] for p in theme.sparkline_points([5, 5], height=40)}, {20})
        self.assertEqual(theme.sparkline_points([None, None]), [None, None])

    def test_range_bar(self):
        self.assertEqual(theme.range_bar(10, 20, 0, 40, width=80), (20, 20))
        self.assertEqual(theme.range_bar(0, 40, 0, 40, width=80), (0, 80))
        left, length = theme.range_bar(20, 20, 0, 40, width=80)
        self.assertEqual(length, 4)  # never invisible
        self.assertLessEqual(left + length, 80)
        left, length = theme.range_bar(40, 40, 0, 40, width=80)
        self.assertEqual((left, length), (76, 4))  # clamped inside the track
        self.assertEqual(theme.range_bar(5, 5, 5, 5, width=80), (0, 80))  # same all week
        self.assertIsNone(theme.range_bar(None, 5, 0, 10))

    def test_rain_bar_height(self):
        self.assertEqual(theme.rain_bar_height(100), theme.RAIN_BAR_MAX)
        self.assertEqual(theme.rain_bar_height(50), theme.RAIN_BAR_MAX / 2)
        self.assertEqual((theme.rain_bar_height(None), theme.rain_bar_height(-5)), (0, 0))
        self.assertEqual(theme.rain_bar_height(150), theme.RAIN_BAR_MAX)


class AppTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_shows_everything(self):
        app = make_app()
        await app.start()
        self.assertTrue(app.current_weather.control.visible)
        self.assertEqual(app.current_weather.temp.value, "22°C")
        self.assertEqual(len(app.hourly.row.controls), 24)
        self.assertEqual(len(app.daily.column.controls), 9)  # 5 rows + 4 dividers
        self.assertTrue(app.right.visible)
        self.assertFalse(app.banner.control.visible)
        self.assertFalse(app.skeleton.control.visible)
        self.assertEqual(app.stats.values["sunrise"].value, "04:55")
        self.assertEqual(app.current_weather.range.value, "H 24°   L 15°")

    async def test_skeleton_and_disabled_refresh_while_first_load_runs(self):
        release = threading.Event()

        def fetch(city):
            release.wait(timeout=5)
            return make_forecast(city)

        app = make_app(fetch)
        task = asyncio.create_task(app.start())
        await asyncio.sleep(0.1)
        self.assertTrue(app.skeleton.control.visible)
        self.assertTrue(app.refresh_button.disabled)
        self.assertTrue(app.loading.visible)
        release.set()
        await task
        self.assertFalse(app.skeleton.control.visible)
        self.assertFalse(app.refresh_button.disabled)

    async def test_network_error_shows_retry(self):
        def fetch(city):
            raise WeatherError("No internet", ErrorKind.NETWORK)

        app = make_app(fetch)
        await app.start()
        self.assertTrue(app.banner.control.visible)
        self.assertTrue(app.banner.retry.visible)
        self.assertEqual(app.banner.icon.icon, ft.Icons.WIFI_OFF_ROUNDED)
        self.assertFalse(app.current_weather.control.visible)

    async def test_city_not_found_has_its_own_icon_and_no_retry(self):
        def fetch(city):
            raise WeatherError("Couldn't find it", ErrorKind.NOT_FOUND)

        app = make_app(fetch)
        await app.start()
        self.assertEqual(app.banner.icon.icon, ft.Icons.SEARCH_OFF_ROUNDED)
        self.assertFalse(app.banner.retry.visible)

    async def test_empty_search_shows_message_without_fetching(self):
        calls = []
        app = make_app(lambda city: calls.append(city) or make_forecast(city))
        await app.start()
        app.search_bar.value = "  "
        await app.on_search(None)
        self.assertTrue(app.banner.control.visible)
        self.assertEqual(calls, ["Durban"])

    async def test_quick_city_chip_loads_that_city(self):
        app = make_app()
        await app.start()
        await app.on_pick("Tokyo")
        self.assertEqual(app.search_bar.value, "Tokyo")
        self.assertEqual(app.current_weather.city.value, "Tokyo, South Africa")  # fixture country

    async def test_units_toggle_changes_display_and_is_saved(self):
        prefs = MemoryPreferences()
        app = make_app(prefs=prefs)
        await app.start()
        await app.on_toggle_units(None)
        self.assertEqual(app.current_weather.temp.value, "72°F")
        self.assertEqual(app.units_button.content, "°F")
        self.assertEqual(json.loads(await prefs.get("unit_settings")), IMPERIAL_UNITS.to_dict())
        await app.on_toggle_units(None)
        self.assertEqual(app.current_weather.temp.value, "22°C")

    async def test_theme_toggle_is_saved_and_restored(self):
        prefs = MemoryPreferences()
        app = make_app(prefs=prefs)
        await app.start()
        await app.on_toggle_theme(None)
        self.assertEqual(app.page.bgcolor, theme.LIGHT_BG)
        self.assertEqual(await prefs.get("theme"), "light")

        reopened = make_app(prefs=prefs)
        await reopened.start()
        self.assertEqual(reopened.page.theme_mode, ft.ThemeMode.LIGHT)

    async def test_saved_city_and_units_are_used_on_start(self):
        prefs = MemoryPreferences({"city": "London", "units": "imperial"})
        app = make_app(prefs=prefs)
        await app.start()
        self.assertEqual(app.search_bar.value, "London")
        self.assertEqual(app.current_weather.temp.value, "72°F")

    async def test_layout_switches_between_one_and_two_columns(self):
        app = make_app(width=1200)
        await app.start()
        self.assertIsInstance(app.body, ft.Row)  # main column + details column
        self.assertIn(app.right, [c.content for c in app.body.controls])
        app.page.width = 500
        app.on_resize(None)
        self.assertIs(app.body, app.main)  # one column, details inside it
        self.assertIn(app.right, app.main.controls)
        self.assertEqual(app.root.width, 500)

    async def test_missing_forecast_sections_are_hidden_not_broken(self):
        def fetch(city):
            fc = make_forecast(city)
            return type(fc)(fc.place, fc.current, (), (), fc.utc_offset_seconds)

        app = make_app(fetch)
        await app.start()
        self.assertTrue(app.current_weather.control.visible)
        self.assertFalse(app.hourly.control.visible)
        self.assertFalse(app.daily.control.visible)
        self.assertEqual(app.current_weather.range.value, "")

    async def test_air_quality_failure_never_hides_the_forecast(self):
        def fetch_air(place):
            raise WeatherError("down", ErrorKind.NETWORK)

        app = make_app(fetch_air=fetch_air)
        await app.start()
        self.assertTrue(app.current_weather.control.visible)
        self.assertFalse(app.banner.control.visible)

    async def test_section_titles_follow_the_data(self):
        app = make_app()
        await app.start()
        self.assertEqual(app.hourly.title.value, "Next 24 hours")
        self.assertEqual(app.daily.title.value, "5-day forecast")

        def short(city):
            fc = make_forecast(city)
            return type(fc)(fc.place, fc.current, fc.hourly[:1], fc.daily[:3], fc.utc_offset_seconds)

        app = make_app(short)
        await app.start()
        self.assertEqual(app.hourly.title.value, "Next hour")
        self.assertEqual(app.daily.title.value, "3-day forecast")

    async def test_rebuilds_only_for_new_data_or_units(self):
        app = make_app()
        await app.start()
        tiles = app.hourly.row.controls
        state = app.controller.state
        app.render(replace(state, status=LOADING))  # same forecast, only a flag changed
        self.assertIs(app.hourly.row.controls, tiles)
        # An equal-valued but *new* forecast object must be drawn.
        app.render(replace(state, forecast=make_forecast("Durban")))
        self.assertIsNot(app.hourly.row.controls, tiles)


UK = Place("London", "United Kingdom", 51.51, -0.13, "England")
ONTARIO = Place("London", "Canada", 42.98, -81.23, "Ontario")


class PlacesUiTests(unittest.IsolatedAsyncioTestCase):
    async def type_text(self, app, text):
        app.search_bar.value = text
        await app.on_query_change(None)

    async def test_typing_shows_suggestions_with_regions(self):
        app = make_app(find_places=lambda q: (UK, ONTARIO))
        await app.start()
        await self.type_text(app, "Lon")
        self.assertTrue(app.suggestions.control.visible)
        tiles = app.suggestions.list.controls
        self.assertEqual([t.subtitle.value for t in tiles], ["England, United Kingdom", "Ontario, Canada"])

    async def test_picking_a_suggestion_opens_that_exact_place(self):
        seen = []
        app = make_app(fetch=lambda t: seen.append(t) or fetch_any(t), find_places=lambda q: (UK, ONTARIO))
        await app.start()
        await self.type_text(app, "Lon")
        await app.on_pick(ONTARIO)
        self.assertEqual(seen[-1], ONTARIO)
        self.assertEqual(app.search_bar.value, "London")
        self.assertEqual(app.current_weather.city.value, "London, Ontario, Canada")
        self.assertFalse(app.suggestions.control.visible)

    async def test_typing_is_debounced(self):
        queries = []
        app = make_app(find_places=lambda q: queries.append(q) or (UK,))
        await app.start()
        app.suggest_delay = 0.05
        app.search_bar.value = "Lo"
        first = asyncio.create_task(app.on_query_change(None))
        await asyncio.sleep(0.01)
        await self.type_text(app, "Lond")
        await first
        self.assertEqual(queries, ["Lond"])

    async def test_pressing_enter_cancels_a_pending_suggestion(self):
        queries = []
        app = make_app(find_places=lambda q: queries.append(q) or (UK,))
        await app.start()
        app.suggest_delay = 0.05
        app.search_bar.value = "London"
        pending = asyncio.create_task(app.on_query_change(None))
        await asyncio.sleep(0.01)
        await app.on_search(None)
        await pending
        self.assertEqual(queries, [])
        self.assertFalse(app.suggestions.control.visible)

    async def test_close_button_hides_suggestions(self):
        app = make_app(find_places=lambda q: (UK,))
        await app.start()
        await self.type_text(app, "Lon")
        await app.on_close_suggestions(None)
        self.assertFalse(app.suggestions.control.visible)

    async def test_quick_cities_until_favourites_take_their_place(self):
        app = make_app()
        await app.start()
        self.assertEqual(chip_labels(app.chips), list(QUICK_CITIES))
        self.assertFalse(app.current_weather.favorite.selected)
        await app.on_toggle_favorite(None)  # star Durban
        self.assertTrue(app.current_weather.favorite.selected)
        self.assertEqual(chip_labels(app.chips), ["Durban"])  # favourites become the quick picks
        self.assertEqual(place_chips(app.chips)[0].leading.icon, ft.Icons.STAR_ROUNDED)
        self.assertEqual([v.name for v in app.favorites_panel.views], ["Durban"])
        self.assertEqual(app.favorites_button.badge.label, "1")
        self.assertEqual(app.last_notice, "Saved Durban to favourites")
        await app.on_toggle_favorite(None)
        self.assertEqual(chip_labels(app.chips), list(QUICK_CITIES))
        self.assertEqual(app.favorites_panel.views, ())
        self.assertIsNone(app.favorites_button.badge)
        self.assertEqual(app.last_notice, "Removed Durban from favourites")

    async def test_favourite_card_opens_the_exact_place(self):
        seen = []
        prefs = MemoryPreferences()
        app = make_app(fetch=lambda t: seen.append(t) or fetch_any(t), prefs=prefs)
        await app.start()
        await app.on_pick(ONTARIO)
        await app.on_toggle_favorite(None)
        reopened = make_app(fetch=lambda t: seen.append(t) or fetch_any(t), prefs=prefs)
        await reopened.start()
        self.assertEqual([v.name for v in reopened.favorites_panel.views], ["London"])
        favourite = reopened.favorites_panel.places[0]
        self.assertEqual(favourite, ONTARIO)
        seen.clear()
        await reopened.on_pick(favourite)
        self.assertEqual(seen, [ONTARIO])

    async def test_star_is_disabled_when_favourites_are_full(self):
        prefs = MemoryPreferences()
        app = make_app(prefs=prefs)
        await app.start()
        for i in range(FAVORITES_MAX):
            await app.controller.toggle_favorite(Place(f"P{i}", "", float(i), float(i)))
        self.assertTrue(app.current_weather.favorite.disabled)
        self.assertIn("full", app.current_weather.favorite.tooltip)

    async def test_recents_row_shows_earlier_places_but_not_the_current_one(self):
        app = make_app()
        await app.start()  # Durban
        self.assertFalse(app.recents.control.visible)
        await app.on_pick("Tokyo")
        self.assertTrue(app.recents.control.visible)
        self.assertEqual(chip_labels(app.recents.chips), ["Durban"])
        recent = app.recents.chips.items[0]
        self.assertIsInstance(recent, Place)
        await app.on_forget_recent(recent)
        self.assertFalse(app.recents.control.visible)

    async def test_favourites_are_not_repeated_in_recents(self):
        app = make_app()
        await app.start()
        await app.on_toggle_favorite(None)  # Durban becomes a favourite
        await app.on_pick("Tokyo")
        self.assertEqual(chip_labels(app.recents.chips), [])


def key(name, ctrl=False, meta=False, alt=False):
    return SimpleNamespace(key=name, ctrl=ctrl, meta=meta, alt=alt, shift=False)


class ModernUiTests(unittest.IsolatedAsyncioTestCase):
    async def test_hero_shows_feels_like_and_wind_direction(self):
        app = make_app()
        await app.start()
        self.assertEqual(app.current_weather.feels.value, "Feels like 24°C")
        self.assertTrue(app.current_weather.wind_arrow.visible)
        # wind FROM 225° (SW) blows TOWARDS 45°: the arrow points there
        self.assertAlmostEqual(app.current_weather.wind_arrow.rotate.angle, math.radians(45))
        self.assertEqual(app.current_weather.wind_label.value, "Wind · SW")

    async def test_missing_wind_direction_hides_the_arrow(self):
        def fetch(city):
            fc = make_forecast(city)
            return replace(fc, current=replace(fc.current, wind_direction=None, feels_like=None))

        app = make_app(fetch)
        await app.start()
        self.assertFalse(app.current_weather.wind_arrow.visible)
        self.assertEqual(app.current_weather.wind_label.value, "Wind")
        self.assertEqual(app.current_weather.feels.value, "")

    async def test_freshness_ticks_without_refetching(self):
        fetched = datetime(2026, 11, 29, 8, 45, tzinfo=timezone.utc)
        calls = []
        app = make_app(lambda c: calls.append(c) or replace(make_forecast(c), fetched_at=fetched))
        app.clock = lambda: fetched + timedelta(seconds=30)
        await app.start()
        self.assertTrue(app.current_weather.updated.value.endswith("· just now"))
        app.clock = lambda: fetched + timedelta(minutes=7)
        app.update_freshness()
        self.assertEqual(app.current_weather.updated.value, "Updated 10:45 · local time · 7 min ago")
        self.assertEqual(len(calls), 1)

    async def test_ticker_is_started_with_the_page(self):
        app = make_app()
        await app.start()
        app.page.run_task.assert_any_call(app._tick)
        quiet = make_app()
        quiet.tick_seconds = 0
        await quiet.start()
        self.assertNotIn(((quiet._tick,),), quiet.page.run_task.call_args_list)

    async def test_stats_grid_has_level_chips_and_hides_missing_air_quality(self):
        app = make_app()
        await app.start()
        d = app.stats
        self.assertEqual(d.values["visibility"].value, "24 km")
        self.assertEqual(d.levels["uv_index"].text.value, "Very high")
        self.assertEqual(d.details["uv_index"].value, "Now 6")
        self.assertFalse(d.tiles["aqi"].visible)  # no reading -> no empty tile

        air = AirQuality(us_aqi=42, pm2_5=8.4, pm10=15.0)
        with_air = make_app(fetch_air=lambda place: air)
        await with_air.start()
        d = with_air.stats
        self.assertTrue(d.tiles["aqi"].visible)
        self.assertEqual(d.values["aqi"].value, "42")
        self.assertEqual(d.levels["aqi"].text.value, "Good")
        self.assertEqual(d.levels["aqi"].control.bgcolor, theme.LEVEL_COLORS["Good"][0])
        self.assertEqual(d.details["aqi"].value, "PM2.5 8.4 µg/m³ · PM10 15 µg/m³")

    async def test_hourly_chart_is_drawn_over_the_tiles(self):
        app = make_app()
        await app.start()
        shapes = app.hourly.chart.shapes
        self.assertTrue(app.hourly.chart.visible)
        self.assertEqual(len(shapes), 1 + 24)  # one line + a dot per hour
        step = theme.HOUR_TILE_WIDTH + theme.HOUR_TILE_GAP
        self.assertEqual(app.hourly.chart.width, 24 * step - theme.HOUR_TILE_GAP)
        self.assertEqual(len(app.hourly.row.controls), 24)

    async def test_hourly_chart_needs_two_points(self):
        def one_hour(city):
            fc = make_forecast(city)
            return replace(fc, hourly=fc.hourly[:1])

        app = make_app(one_hour)
        await app.start()
        self.assertFalse(app.hourly.chart.visible)

    async def test_daily_rows_expand_one_at_a_time(self):
        app = make_app()
        await app.start()
        daily = app.daily
        self.assertEqual(len(daily.column.controls), 9)  # unchanged: 5 rows + 4 dividers
        self.assertFalse(any(p.visible for p in daily.panels))
        app.page.update.reset_mock()
        daily.toggle(1)
        self.assertEqual([p.visible for p in daily.panels], [False, True, False, False, False])
        self.assertEqual(daily.chevrons[1].icon, ft.Icons.EXPAND_LESS_ROUNDED)
        app.page.update.assert_called()
        daily.toggle(3)
        self.assertEqual([p.visible for p in daily.panels], [False, False, False, True, False])
        daily.toggle(3)
        self.assertFalse(any(p.visible for p in daily.panels))

    async def test_open_day_stays_open_across_a_units_toggle(self):
        app = make_app()
        await app.start()
        app.daily.toggle(2)
        await app.on_toggle_units(None)
        self.assertTrue(app.daily.panels[2].visible)

    async def test_theme_cycles_dark_light_system(self):
        prefs = MemoryPreferences()
        app = make_app(prefs=prefs)
        await app.start()
        app.page.platform_brightness = ft.Brightness.DARK
        await app.on_toggle_theme(None)
        self.assertEqual((app.page.theme_mode, await prefs.get("theme")), (ft.ThemeMode.LIGHT, "light"))
        await app.on_toggle_theme(None)
        self.assertEqual((app.page.theme_mode, await prefs.get("theme")), (ft.ThemeMode.SYSTEM, "system"))
        self.assertEqual(app.page.bgcolor, theme.DARK_BG)  # follows the OS
        self.assertIn("System", app.theme_button.tooltip)
        await app.on_toggle_theme(None)
        self.assertEqual(app.page.theme_mode, ft.ThemeMode.DARK)

    async def test_system_theme_follows_os_changes_only_in_system_mode(self):
        app = make_app(prefs=MemoryPreferences({"theme": "system"}))
        app.page.platform_brightness = ft.Brightness.LIGHT
        await app.start()
        self.assertEqual(app.page.bgcolor, theme.LIGHT_BG)
        app.page.platform_brightness = ft.Brightness.DARK
        app.on_brightness_change(None)
        self.assertEqual(app.page.bgcolor, theme.DARK_BG)

        fixed = make_app(prefs=MemoryPreferences({"theme": "light"}))
        await fixed.start()
        fixed.page.platform_brightness = ft.Brightness.DARK
        fixed.on_brightness_change(None)
        self.assertEqual(fixed.page.bgcolor, theme.LIGHT_BG)

    async def test_rain_uses_the_theme_token_so_no_redraw_is_needed(self):
        def rain_texts(app):
            hour = app.hourly.row.controls[0].content.controls[-1].controls[1]
            day = app.daily.column.controls[0].content.controls[0].controls[2].controls[1]
            return hour.color, day.color

        app = make_app()
        await app.start()  # dark
        self.assertEqual(rain_texts(app), (ft.Colors.TERTIARY, ft.Colors.TERTIARY))
        app.daily.toggle(1)
        rows = app.daily.column.controls
        await app.on_toggle_theme(None)  # -> light
        self.assertIs(app.daily.column.controls, rows)  # nothing rebuilt
        self.assertTrue(app.daily.panels[1].visible)  # the open day stays open

    async def test_theme_switch_recolours_the_hero_and_cards(self):
        app = make_app(prefs=MemoryPreferences({"theme": "light"}))
        await app.start()
        hero = app.current_weather
        self.assertEqual(hero.temp.color, theme.HERO_INK)  # dark ink on a pastel gradient
        self.assertEqual(hero.control.gradient.colors, list(weather_codes.LIGHT_PALETTES["cloud"]))
        self.assertIsNotNone(app.stats_card.shadow)  # soft shadow on light cards
        self.assertEqual(app.page.bgcolor, theme.LIGHT_BG)
        await app.on_toggle_theme(None)  # light -> system (OS reports light in tests)
        await app.on_toggle_theme(None)  # -> dark
        self.assertEqual(hero.temp.color, ft.Colors.WHITE)
        self.assertEqual(hero.control.gradient.colors, list(weather_codes.PALETTES["cloud"]))
        self.assertIsNone(app.stats_card.shadow)  # borders, not shadows, on dark
        self.assertEqual(app.page.bgcolor, theme.DARK_BG)

    async def test_unknown_saved_theme_falls_back_to_dark(self):
        app = make_app(prefs=MemoryPreferences({"theme": "purple"}))
        await app.start()
        self.assertEqual(app.page.theme_mode, ft.ThemeMode.DARK)

    async def test_keyboard_shortcuts(self):
        calls = []
        app = make_app(lambda c: calls.append(c) or make_forecast(c), find_places=lambda q: (UK,))
        await app.start()
        await app.on_key(key("R", ctrl=True))
        await app.on_key(key("r", meta=True))
        await app.on_key(key("F5"))
        self.assertEqual(len(calls), 4)  # start + 3 refreshes
        await app.on_key(key("R"))  # plain R is just typing
        self.assertEqual(len(calls), 4)

        app.search_bar.field.focus = mock.AsyncMock()
        await app.on_key(key("/"))
        app.search_bar.field.focus.assert_awaited_once()

        app.search_bar.value = "Lon"
        await app.on_query_change(None)
        self.assertTrue(app.suggestions.control.visible)
        await app.on_key(key("Escape"))
        self.assertFalse(app.suggestions.control.visible)


NOW = datetime(2026, 11, 29, 8, 45, tzinfo=timezone.utc)


class OfflineUiTests(unittest.IsolatedAsyncioTestCase):
    async def previous_run(self, prefs):
        app = make_app(lambda c: replace(fetch_any(c), fetched_at=NOW), prefs=prefs)
        app.clock = lambda: NOW
        await app.start()

    async def test_offline_start_shows_the_saved_forecast_with_retry(self):
        prefs = MemoryPreferences()
        await self.previous_run(prefs)

        def offline(city):
            raise WeatherError("No internet connection.", ErrorKind.NETWORK)

        app = make_app(offline, prefs=prefs)
        app.clock = lambda: NOW + timedelta(hours=2)
        await app.start()
        self.assertTrue(app.current_weather.control.visible)
        self.assertTrue(app.right.visible)
        self.assertTrue(app.current_weather.cached.visible)
        self.assertTrue(app.banner.control.visible)
        self.assertTrue(app.banner.retry.visible)
        self.assertFalse(app.skeleton.control.visible)
        self.assertEqual(app.current_weather.updated.value, "Updated 10:45 · local time · 2 h ago")
        self.assertEqual(app.hourly.row.controls[0].content.controls[0].value, "12:00")  # not "Now"

    def test_retry_button_uses_the_banner_text_colour(self):
        style = make_app().banner.retry.style
        self.assertEqual((style.color, style.icon_color),
                         (ft.Colors.ON_ERROR_CONTAINER, ft.Colors.ON_ERROR_CONTAINER))

    async def test_saved_forecast_replaces_the_skeleton_while_loading(self):
        prefs = MemoryPreferences()
        await self.previous_run(prefs)
        release = threading.Event()

        def slow(city):
            release.wait(timeout=5)
            return replace(fetch_any(city), fetched_at=NOW)

        app = make_app(slow, prefs=prefs)
        app.clock = lambda: NOW + timedelta(minutes=30)
        task = asyncio.create_task(app.start())
        await asyncio.sleep(0.1)
        self.assertFalse(app.skeleton.control.visible)  # instant start, no grey boxes
        self.assertTrue(app.current_weather.control.visible)
        self.assertTrue(app.current_weather.cached.visible)
        release.set()
        await task
        self.assertFalse(app.current_weather.cached.visible)  # fresh data replaced it

    async def test_tick_updates_the_age_and_auto_refreshes_when_stale(self):
        calls = []
        app = make_app(lambda c: calls.append(c) or replace(fetch_any(c), fetched_at=app.clock()))
        app.clock = lambda: NOW
        await app.start()
        app.clock = lambda: NOW + timedelta(minutes=5)
        await app.tick()
        self.assertTrue(app.current_weather.updated.value.endswith("5 min ago"))
        self.assertEqual(len(calls), 1)
        app.clock = lambda: NOW + timedelta(minutes=16)
        await app.tick()
        self.assertEqual(len(calls), 2)
        self.assertTrue(app.current_weather.updated.value.endswith("just now"))

    async def test_a_failing_tick_does_not_stop_the_clock(self):
        app = make_app()
        app.tick_seconds = 0
        ticks = []

        async def flaky():
            ticks.append(1)
            if len(ticks) == 1:
                raise RuntimeError("boom")
            if len(ticks) == 3:
                raise asyncio.CancelledError

        app.tick = flaky
        with self.assertLogs("weather_dashboard.dashboard", level="ERROR"):
            with self.assertRaises(asyncio.CancelledError):
                await app._tick()
        self.assertEqual(len(ticks), 3)


class FletCompatibilityTests(unittest.TestCase):
    def test_search_field_avoids_options_removed_in_flet_1_3(self):
        field = make_app().search_bar.field
        self.assertIsNone(field.border_radius)
        self.assertIsNone(field.border_color)
        self.assertIsInstance(field.border, ft.OutlineInputBorder)


class StorageSafetyTests(unittest.IsolatedAsyncioTestCase):
    async def test_broken_storage_falls_back_to_memory_without_hanging(self):
        store = SharedPreferencesStore(page=None)

        class Broken:
            async def get(self, key):
                raise RuntimeError("no client")

            async def set(self, key, value):
                raise RuntimeError("no client")

        store._backend = Broken()
        await store.set("city", "Tokyo")
        self.assertEqual(await store.get("city", "x"), "Tokyo")  # served from memory

    async def test_slow_storage_times_out(self):
        class Slow:
            async def get(self, key):
                await asyncio.sleep(10)

        store = SharedPreferencesStore(page=None)
        store.timeout = 0.05
        store._backend = Slow()
        self.assertEqual(await store.get("city", "fallback"), "fallback")


if __name__ == "__main__":  # at the end, so running this file directly includes every class
    unittest.main()


def all_texts(control):
    """Every Text value under a control (to check what a panel actually shows)."""
    found = []
    stack = [control]
    while stack:
        node = stack.pop()
        if isinstance(node, ft.Text) and isinstance(node.value, str):
            found.append(node.value)
        for attr in ("content", "controls", "title", "subtitle", "leading"):
            child = getattr(node, attr, None)
            if isinstance(child, list):
                stack.extend(child)
            elif isinstance(child, ft.Control):
                stack.append(child)
    return found


def choose(app, measurement, unit):
    """Tap a segment in the settings dialog (through the real on_change handler)."""
    button = app.unit_settings.buttons[measurement]
    return button.on_change(SimpleNamespace(control=SimpleNamespace(selected=[unit])))


class UnitSettingsUiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.prefs = MemoryPreferences()
        self.app = make_app(fetch=lambda c: self.calls.append(c) or fetch_any(c), prefs=self.prefs)
        await self.app.start()
        self.app.daily.toggle(2)  # Tuesday's details open: 12.4 mm rain, 35.5 km/h wind

    async def test_settings_button_opens_the_dialog_showing_current_units(self):
        await self.app.on_open_settings(None)
        self.app.page.show_dialog.assert_called_once_with(self.app.unit_settings.control)
        selected = {m: b.selected for m, b in self.app.unit_settings.buttons.items()}
        self.assertEqual(selected, {"temperature": ["celsius"], "wind_speed": ["kmh"],
                                    "precipitation": ["mm"], "pressure": ["hpa"], "distance": ["km"]})
        await self.app.on_close_settings(None)
        self.app.page.pop_dialog.assert_called_once()

    async def test_wind_change_updates_every_wind_value_without_refetching(self):
        await choose(self.app, "wind_speed", "ms")
        self.assertEqual(self.app.current_weather.wind.value, "3.4 m/s")  # 12.3 km/h
        self.assertEqual(self.app.stats.values["gusts"].value, "7 m/s")  # 25.2 km/h
        panel = all_texts(self.app.daily.panels[2])
        self.assertIn("9.9 m/s", panel)  # 35.5 km/h max wind
        self.assertFalse(any("km/h" in t for t in all_texts(self.app.root)))
        self.assertEqual(self.calls, ["Durban"])

    async def test_temperature_change_updates_card_lists_and_chart(self):
        await choose(self.app, "temperature", "fahrenheit")
        card = self.app.current_weather
        self.assertEqual(card.temp.value, "72°F")
        self.assertEqual(card.feels.value, "Feels like 75°F")
        self.assertEqual(card.range.value, "H 76°   L 59°")
        self.assertEqual(self.app.stats.values["dew_point"].value, "62°F")
        first_hour = self.app.hourly.row.controls[0].content.controls[2].value
        self.assertEqual(first_hour, "68°")  # 20 °C
        today = all_texts(self.app.daily.column.controls[0])
        self.assertIn("59°", today)
        self.assertIn("76°", today)
        self.assertEqual(self.app.units_button.content, "°F")
        self.assertFalse(any(t.endswith("°C") for t in all_texts(self.app.root)))
        self.assertEqual(self.calls, ["Durban"])

    async def test_rain_pressure_and_visibility_changes(self):
        await choose(self.app, "precipitation", "inch")
        await choose(self.app, "pressure", "inhg")
        await choose(self.app, "distance", "mile")
        stats = self.app.stats.values
        self.assertEqual(stats["precipitation"].value, "0.02 in")
        self.assertEqual(stats["pressure"].value, "29.98 inHg")
        self.assertEqual(stats["visibility"].value, "15 mi")
        self.assertIn("0.49 in", all_texts(self.app.daily.panels[2]))  # 12.4 mm
        self.assertTrue(self.app.daily.panels[2].visible)  # still open after the redraw

    async def test_presets_apply_everything_and_update_the_dialog(self):
        await self.app.unit_settings.imperial_button.on_click(None)
        self.assertEqual(self.app.controller.state.units, IMPERIAL_UNITS)
        self.assertEqual(self.app.unit_settings.buttons["wind_speed"].selected, ["mph"])
        self.assertEqual(self.app.current_weather.wind.value, "7.6 mph")
        await self.app.unit_settings.metric_button.on_click(None)
        self.assertEqual(self.app.current_weather.wind.value, "12.3 km/h")
        self.assertEqual(self.app.unit_settings.buttons["wind_speed"].selected, ["kmh"])

    async def test_quick_toggle_from_custom_settings(self):
        await choose(self.app, "wind_speed", "ms")  # custom: °C with m/s
        self.assertIn("imperial", self.app.units_button.tooltip)
        await self.app.on_toggle_units(None)
        self.assertEqual(self.app.controller.state.units, IMPERIAL_UNITS)
        self.assertIn("metric", self.app.units_button.tooltip)
        await self.app.on_toggle_units(None)
        self.assertEqual(self.app.controller.state.units, METRIC_UNITS)

    async def test_choices_survive_a_restart(self):
        await choose(self.app, "wind_speed", "ms")
        await choose(self.app, "temperature", "fahrenheit")
        reopened = make_app(prefs=self.prefs)
        await reopened.start()
        self.assertEqual(reopened.current_weather.wind.value, "3.4 m/s")
        self.assertEqual(reopened.current_weather.temp.value, "72°F")
        self.assertEqual(reopened.unit_settings.buttons["wind_speed"].selected, ["ms"])
