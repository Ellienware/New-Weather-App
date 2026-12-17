"""Headless UI tests for the Favourites section and the comparison dialog, driven
through the real Flet controls (the page is a stand-in)."""

import unittest
from dataclasses import replace
from types import SimpleNamespace

import flet as ft
from test_dashboard import make_page

from fixtures import make_forecast, place_for
from weather_dashboard.config import COMPARE_MAX
from weather_dashboard.dashboard import WeatherDashboard
from weather_dashboard.errors import ErrorKind, WeatherError
from weather_dashboard.models import Place
from weather_dashboard.services.preferences import MemoryPreferences
from weather_dashboard.utils.unit_converter import IMPERIAL_UNITS


class Recorder:
    """Weather by place or name; `failing` names raise a network error."""

    def __init__(self, failing=()):
        self.calls = []
        self.failing = set(failing)

    def __call__(self, target):
        name = target.name if isinstance(target, Place) else target
        self.calls.append(name)
        if name in self.failing:
            raise WeatherError("No internet connection.", ErrorKind.NETWORK)
        place = target if isinstance(target, Place) else place_for(target)
        return replace(make_forecast(name), place=place)


def make_app(fetch, prefs=None, geocode=place_for):
    app = WeatherDashboard(make_page(), fetch=fetch, prefs=prefs or MemoryPreferences(),
                           geocode=geocode)
    app.suggest_delay = 0
    return app


def texts(control):
    """Every Text value inside a control, depth first."""
    found = []

    def walk(c):
        if isinstance(c, ft.Text):
            found.append(c.value)
        for attr in ("content", "controls", "items"):
            child = getattr(c, attr, None)
            if isinstance(child, list):
                for x in child:
                    walk(x)
            elif isinstance(child, ft.Control):
                walk(child)

    walk(control)
    return found


def menu_item(card, label):
    menu = card.content.controls[-1]
    return next(i for i in menu.items if i.content == label)


def table_row(app, label):
    row = next(r for r in app.comparison_dialog.table.rows if texts(r.cells[0].content) == [label])
    return [texts(c.content)[0] for c in row.cells[1:]]


async def with_favourites(fetch, names, prefs=None):
    prefs = prefs or MemoryPreferences()
    app = make_app(fetch, prefs)
    await app.start()
    for name in names:
        await app.controller.add_favorite(place_for(name))
    await app.load_favorites()
    return app


class FavouritesSectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_cards_show_name_temperature_and_condition(self):
        app = await with_favourites(Recorder(), ["Tokyo", "Lima"])
        self.assertEqual([v.name for v in app.favorites_panel.views], ["Tokyo", "Lima"])
        card = app.favorites_panel.list.controls[0]
        self.assertTrue({"Tokyo", "22°C", "Partly cloudy"} <= set(texts(card)))
        self.assertEqual(app.favorites_panel.count.value, "2/8")

    async def test_clicking_a_card_opens_that_city(self):
        fetch = Recorder()
        app = await with_favourites(fetch, ["Tokyo"])
        await app.favorites_panel.list.controls[0].on_click(None)
        self.assertEqual(app.controller.state.forecast.place, place_for("Tokyo"))

    async def test_the_city_on_screen_is_not_fetched_again_for_its_card(self):
        fetch = Recorder()
        app = make_app(fetch)
        await app.start()  # loads Durban
        await app.on_toggle_favorite(None)
        self.assertEqual(fetch.calls, ["Durban"])
        self.assertEqual(app.favorites_panel.views[0].temp, "22°C")

    async def test_remove_from_the_menu(self):
        prefs = MemoryPreferences()
        app = await with_favourites(Recorder(), ["Tokyo", "Lima"], prefs)
        await menu_item(app.favorites_panel.list.controls[0], "Remove from favourites").on_click(None)
        self.assertEqual([v.name for v in app.favorites_panel.views], ["Lima"])
        self.assertEqual([p.name for p in app.controller.state.favorites], ["Lima"])

    async def test_drag_and_menu_reordering_is_saved(self):
        prefs = MemoryPreferences()
        app = await with_favourites(Recorder(), ["Tokyo", "Lima", "Oslo"], prefs)
        await app.favorites_panel.list.on_reorder(SimpleNamespace(old_index=2, new_index=0))
        self.assertEqual([v.name for v in app.favorites_panel.views], ["Oslo", "Tokyo", "Lima"])
        await menu_item(app.favorites_panel.list.controls[0], "Move down").on_click(None)
        self.assertEqual([v.name for v in app.favorites_panel.views], ["Tokyo", "Oslo", "Lima"])
        first = app.favorites_panel.list.controls[0]
        self.assertTrue(menu_item(first, "Move up").disabled)

        restarted = await with_favourites(Recorder(), [], prefs)
        self.assertEqual([v.name for v in restarted.favorites_panel.views], ["Tokyo", "Oslo", "Lima"])

    async def test_a_failing_favourite_does_not_affect_the_others(self):
        fetch = Recorder(failing={"Atlantis"})
        app = await with_favourites(fetch, ["Tokyo", "Atlantis", "Lima"])
        tokyo, atlantis, lima = app.favorites_panel.views
        self.assertEqual((tokyo.temp, lima.temp), ("22°C", "22°C"))
        self.assertEqual((atlantis.status, atlantis.failed), ("Couldn't load", True))
        card = app.favorites_panel.list.controls[1]
        fetch.failing.clear()
        await menu_item(card, "Try again").on_click(None)
        self.assertEqual(app.favorites_panel.views[1].temp, "22°C")

    async def test_ticks_use_the_cache_and_do_not_hammer_a_failing_city(self):
        fetch = Recorder(failing={"Atlantis"})
        app = await with_favourites(fetch, ["Tokyo", "Atlantis"])
        fetch.calls.clear()
        app.controller.auto_refresh = _noop  # this test is about the favourites only
        for _ in range(4):
            await app.tick()
        self.assertEqual(fetch.calls, [])

    async def test_refresh_button_reloads_every_favourite(self):
        fetch = Recorder()
        app = await with_favourites(fetch, ["Tokyo", "Lima"])
        fetch.calls.clear()
        await app.favorites_panel.refresh_button.on_click(None)
        self.assertEqual(sorted(fetch.calls), ["Lima", "Tokyo"])

    async def test_cards_follow_the_temperature_unit_without_refetching(self):
        fetch = Recorder()
        app = await with_favourites(fetch, ["Tokyo"])
        fetch.calls.clear()
        await app.controller.set_units(IMPERIAL_UNITS)
        self.assertEqual(app.favorites_panel.views[0].temp, "72°F")
        self.assertEqual(fetch.calls, [])


async def _noop():
    return None


class ComparisonDialogTests(unittest.IsolatedAsyncioTestCase):
    async def test_opens_with_the_current_city_and_favourites_compared(self):
        fetch = Recorder()
        app = await with_favourites(fetch, ["Tokyo", "Lima"])
        fetch.calls.clear()
        await app.compare_button.on_click(None)
        app.page.show_dialog.assert_called_once_with(app.comparison_dialog.control)
        self.assertEqual([p.name for p in app.comparison.selected], ["Durban", "Tokyo", "Lima"])
        self.assertEqual(fetch.calls, [])  # all three were already loaded
        self.assertEqual(table_row(app, "Temperature"), ["22°C", "22°C", "22°C", "0°C"])

    async def test_chips_add_and_remove_cities(self):
        app = await with_favourites(Recorder(), ["Tokyo"])
        await app.favorites_panel.compare_button.on_click(None)
        chips = app.comparison_dialog.chips.controls
        self.assertEqual([c.label.value for c in chips], ["Durban", "Tokyo"])
        await chips[1].on_select(None)  # untick Tokyo: one city left
        self.assertIsNone(app.comparison_dialog.table)
        self.assertTrue(app.comparison_dialog.hint.visible)

    async def test_any_city_can_be_added_by_name(self):
        fetch = Recorder()
        app = await with_favourites(fetch, [])
        await app.on_open_comparison(None)
        app.comparison_dialog.add_field.value = "Reykjavik"
        await app.comparison_dialog.add_button.on_click(None)
        self.assertEqual([p.name for p in app.comparison.selected], ["Durban", "Reykjavik"])
        self.assertEqual(app.comparison_dialog.add_field.value, "")
        self.assertIsNotNone(app.comparison_dialog.table)

    async def test_a_city_that_cannot_be_found_shows_an_inline_message(self):
        def geocode(name):
            raise WeatherError(f"Couldn't find a city called “{name}”.", ErrorKind.NOT_FOUND)

        app = make_app(Recorder(), geocode=geocode)
        await app.start()
        await app.on_open_comparison(None)
        await app.on_compare_add("Nowhere")
        self.assertTrue(app.comparison_dialog.message.visible)
        self.assertIn("Nowhere", app.comparison_dialog.message.value)

    async def test_without_a_geocoder_the_add_field_has_no_handler(self):
        app = make_app(Recorder(), geocode=None)
        self.assertIsNone(app.comparison_dialog._on_add)

    async def test_one_failing_city_keeps_its_own_column(self):
        fetch = Recorder(failing={"Atlantis"})
        app = await with_favourites(fetch, ["Tokyo", "Atlantis"])
        await app.on_open_comparison(None)
        self.assertEqual(table_row(app, "Temperature")[:3], ["22°C", "22°C", "—"])
        fetch.failing.clear()
        await app.on_compare_retry(place_for("Atlantis"))
        self.assertEqual(table_row(app, "Temperature")[:3], ["22°C", "22°C", "22°C"])

    async def test_comparison_uses_the_chosen_units(self):
        app = await with_favourites(Recorder(), ["Tokyo"])
        await app.controller.set_units(IMPERIAL_UNITS)
        await app.on_open_comparison(None)
        self.assertEqual(table_row(app, "Temperature")[:2], ["72°F", "72°F"])

    async def test_limit_disables_further_chips(self):
        app = await with_favourites(Recorder(), [f"C{i}" for i in range(COMPARE_MAX + 1)])
        await app.on_open_comparison(None)
        self.assertEqual(len(app.comparison.selected), COMPARE_MAX)
        unselected = [c for c in app.comparison_dialog.chips.controls if not c.selected]
        self.assertTrue(unselected and all(c.disabled for c in unselected))
        self.assertTrue(app.comparison_dialog.add_field.disabled)

    async def test_close_and_dismiss(self):
        app = await with_favourites(Recorder(), ["Tokyo"])
        await app.on_open_comparison(None)
        await app.on_close_comparison(None)
        app.page.pop_dialog.assert_called_once()
        self.assertFalse(app._comparison_open)
        await app.on_open_comparison(None)
        await app.on_comparison_dismissed(None)
        self.assertFalse(app._comparison_open)

    async def test_refresh_reloads_every_compared_city(self):
        fetch = Recorder()
        app = await with_favourites(fetch, ["Tokyo"])
        await app.on_open_comparison(None)
        fetch.calls.clear()
        await app.comparison_dialog.refresh_button.on_click(None)
        self.assertEqual(sorted(fetch.calls), ["Durban", "Tokyo"])


if __name__ == "__main__":
    unittest.main()
