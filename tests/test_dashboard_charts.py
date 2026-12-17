"""The charts panel inside the dashboard: real controls, stand-in page."""

import asyncio
import threading
import unittest
from dataclasses import replace
from datetime import timedelta

import flet as ft
import flet.canvas as cv
from test_dashboard import NOW, fetch_any, make_app

from fixtures import make_forecast
from weather_dashboard.components.weather_charts import LOADING_TEXT, STALE_TEXT
from weather_dashboard.config import PREF_CHART
from weather_dashboard.errors import ErrorKind, WeatherError
from weather_dashboard.presentation.charts import ChartKind
from weather_dashboard.services.preferences import MemoryPreferences
from weather_dashboard.theme import compute_layout


def plotted(app):
    """Values of the chart's first series as currently shown."""
    return app.charts.view.chart.chart.series[0].values


def offline(city):
    raise WeatherError("No internet connection.", ErrorKind.NETWORK)


class ChartsOnScreenTests(unittest.IsolatedAsyncioTestCase):
    async def test_hidden_until_something_happens(self):
        app = make_app()
        self.assertFalse(app.charts.control.visible)

    async def test_temperature_chart_from_the_loaded_forecast(self):
        app = make_app()
        await app.start()
        view = app.charts.view
        self.assertTrue(app.charts.control.visible)
        self.assertEqual(view.title.value, "Temperature")
        forecast = app.controller.state.forecast
        self.assertEqual(plotted(app), tuple(float(round(h.temperature)) for h in forecast.hourly))
        self.assertEqual(len(view.chart.hits.controls), 24)
        self.assertGreater(len(view.chart.canvas.shapes), 0)
        self.assertFalse(view.status.visible)

    async def test_loading_state_before_the_first_forecast(self):
        release = threading.Event()

        def slow(city):
            release.wait(timeout=5)
            return make_forecast(city)

        app = make_app(slow)
        task = asyncio.create_task(app.start())
        await asyncio.sleep(0.1)
        self.assertTrue(app.charts.control.visible)
        self.assertEqual(app.charts.view.state_text.value, LOADING_TEXT)
        self.assertTrue(app.charts.expand_button.disabled)
        release.set()
        await task
        self.assertFalse(app.charts.view.state_box.visible)
        self.assertTrue(app.charts.view.chart.control.visible)

    async def test_error_state_when_there_is_no_forecast(self):
        app = make_app(offline)
        await app.start()
        self.assertTrue(app.charts.control.visible)
        self.assertTrue(app.charts.view.state_box.visible)
        self.assertEqual(app.charts.view.state_text.value, "No internet connection.")

    async def test_failed_refresh_keeps_the_chart_with_a_note(self):
        calls = []

        def flaky(city):
            calls.append(city)
            if len(calls) > 1:
                raise WeatherError("No internet connection.", ErrorKind.NETWORK)
            return make_forecast(city)

        app = make_app(flaky)
        await app.start()
        await app.on_refresh(None)
        self.assertTrue(app.charts.view.chart.control.visible)
        self.assertEqual(app.charts.view.status.value, STALE_TEXT)

    async def test_switching_charts_is_remembered(self):
        prefs = MemoryPreferences()
        app = make_app(prefs=prefs)
        await app.start()
        await app.charts.view.chips.controls[2].on_select(None)
        self.assertEqual(app.charts.view.title.value, "Chance of rain")
        self.assertEqual(app.charts.expanded.title.value, "Chance of rain")  # the dialog follows
        self.assertEqual(await prefs.get(PREF_CHART), "rain")
        again = make_app(prefs=prefs)
        await again.start()
        self.assertEqual(again.charts.view.selected, ChartKind.RAIN)

    async def test_unknown_saved_chart_falls_back_to_temperature(self):
        app = make_app(prefs=MemoryPreferences({PREF_CHART: "pie"}))
        await app.start()
        self.assertEqual(app.charts.view.selected, ChartKind.TEMPERATURE)

    async def test_units_change_redraws_without_a_new_download(self):
        calls = []
        app = make_app(lambda c: calls.append(c) or fetch_any(c))
        await app.start()
        await app.on_toggle_units(None)
        self.assertEqual(calls, ["Durban"])
        self.assertEqual(app.charts.view.subtitle.value, "Next 24 hours · °F")
        self.assertEqual(plotted(app)[0], 68.0)

    async def test_rain_bars_follow_the_theme(self):
        app = make_app()
        await app.start()
        await app.on_select_chart(ChartKind.RAIN)

        def bar_colours():
            return {s.paint.color for s in app.charts.view.chart.canvas.shapes if isinstance(s, cv.Rect)}

        # A theme token: the scheme supplies the right blue for each theme.
        self.assertEqual(bar_colours(), {ft.Colors.TERTIARY})
        await app.on_toggle_theme(None)  # dark -> light
        self.assertEqual(bar_colours(), {ft.Colors.TERTIARY})

    async def test_offline_start_labels_real_hours_not_now(self):
        prefs = MemoryPreferences()
        first = make_app(lambda c: replace(fetch_any(c), fetched_at=NOW), prefs=prefs)
        first.clock = lambda: NOW
        await first.start()
        app = make_app(offline, prefs=prefs)
        app.clock = lambda: NOW + timedelta(hours=2)
        await app.start()
        chart = app.charts.view.chart.chart
        self.assertEqual(chart.x_labels[0], "12:00")
        self.assertEqual(app.charts.view.status.value, STALE_TEXT)


class ChartLayoutTests(unittest.IsolatedAsyncioTestCase):
    async def test_desktop_has_a_dedicated_chart_section_in_the_main_column(self):
        app = make_app(width=1280)
        await app.start()
        main = app.main.controls
        self.assertLess(main.index(app.hourly_box), main.index(app.charts.control))  # below hourly
        self.assertNotIn(app.charts.control, app.right.controls)
        layout = compute_layout(1280)
        self.assertEqual(app.charts.view.chart.canvas.width, layout.main_width - 40)

    async def test_resizing_redraws_at_the_new_width(self):
        app = make_app(width=1280)
        await app.start()
        app.page.width = 400
        app.on_resize(None)
        self.assertEqual(app.charts.view.chart.canvas.width, compute_layout(400).content_width - 40)
        self.assertEqual(app.main.controls[-1], app.charts.control)  # phones: last, after the details

    async def test_expand_close_and_dismiss(self):
        app = make_app()
        await app.start()
        await app.charts.expand_button.on_click(None)
        app.page.show_dialog.assert_called_once_with(app.charts.dialog)
        self.assertTrue(app._charts_open)
        self.assertEqual(app.charts.expanded.chart.chart, app.charts.view.chart.chart)
        await app.on_close_charts(None)
        app.page.pop_dialog.assert_called_once()
        await app.on_expand_charts(None)
        await app.on_charts_dismissed(None)
        self.assertFalse(app._charts_open)

    async def test_expand_does_nothing_without_a_forecast(self):
        app = make_app(offline)
        await app.start()
        await app.on_expand_charts(None)
        app.page.show_dialog.assert_not_called()


if __name__ == "__main__":
    unittest.main()
