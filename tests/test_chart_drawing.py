"""Chart geometry (pixel positions) and the canvas component: what is drawn,
tooltips per point, and the loading / empty / error states."""

import unittest
from dataclasses import replace

import flet as ft
import flet.canvas as cv

from fixtures import make_forecast
from weather_dashboard.components.weather_charts import (
    LOADING_TEXT,
    NO_DATA_TEXT,
    STALE_TEXT,
    UPDATING_TEXT,
    ChartView,
    WeatherChartsPanel,
    chart_shapes,
)
from weather_dashboard.presentation.chart_geometry import (
    BOTTOM_PAD,
    MIN_LABEL_SPACING,
    TOP_PAD,
    bar_rect,
    label_indexes,
    line_points,
    make_frame,
    runs,
    slot_width,
    x_center,
    y_for,
)
from weather_dashboard.presentation.charts import Axis, ChartKind, build_charts, rain_chart, temperature_chart

AXIS = Axis(0.0, 100.0, (0.0, 50.0, 100.0), ("0", "50", "100"))


async def noop(*args):
    return None


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.frame = make_frame(434, 210)

    def test_plot_area(self):
        f = self.frame
        self.assertEqual((f.top, f.plot_bottom), (TOP_PAD, 210 - BOTTOM_PAD))
        self.assertEqual(f.left + f.plot_width + f.right, 434)

    def test_points_sit_in_the_middle_of_equal_slots(self):
        slot = slot_width(self.frame, 24)
        self.assertAlmostEqual(x_center(self.frame, 24, 0), self.frame.left + slot / 2)
        last = self.frame.left + self.frame.plot_width - slot / 2
        self.assertAlmostEqual(x_center(self.frame, 24, 23), last)

    def test_values_map_upwards_and_are_clamped(self):
        f = self.frame
        self.assertEqual(y_for(100, AXIS, f), f.top)
        self.assertEqual(y_for(0, AXIS, f), f.plot_bottom)
        self.assertAlmostEqual(y_for(50, AXIS, f), f.top + f.plot_height / 2)
        self.assertEqual(y_for(150, AXIS, f), f.top)
        self.assertEqual(y_for(-10, AXIS, f), f.plot_bottom)

    def test_bars_stay_inside_their_slot_and_never_vanish(self):
        x, y, width, height = bar_rect(self.frame, AXIS, 24, 3, 0, 60)
        self.assertLess(width, slot_width(self.frame, 24))
        self.assertAlmostEqual(y + height, self.frame.plot_bottom)
        self.assertAlmostEqual(x + width / 2, x_center(self.frame, 24, 3))
        zero = bar_rect(self.frame, AXIS, 24, 0, 0, 0)
        self.assertEqual(zero[3], 2.0)  # a 0 % bar is still a visible sliver
        self.assertLessEqual(zero[1] + zero[3], self.frame.plot_bottom)

    def test_time_labels_never_overlap_and_land_on_round_hours(self):
        for width in (200, 300, 434, 520, 900):
            with self.subTest(width=width):
                plot = make_frame(width, 210).plot_width
                shown = label_indexes(24, plot)
                self.assertEqual(shown[0], 0)
                step = shown[1] - shown[0]
                self.assertIn(step, (1, 2, 3, 4, 6, 8, 12, 24))
                self.assertGreaterEqual(step * plot / 24, MIN_LABEL_SPACING)
        self.assertEqual(label_indexes(0, 400), ())
        self.assertEqual(label_indexes(5, 400, spacing=30, steps=(1, 2)), (0, 1, 2, 3, 4))

    def test_gaps_split_lines(self):
        self.assertEqual(runs([1, 2, None, 3, None, None, 4, 5]), ((0, 1), (3,), (6, 7)))
        self.assertEqual(runs([None]), ())
        points = line_points(self.frame, AXIS, [10, None, 20, 30])
        self.assertEqual([len(r) for r in points], [1, 2])


class ShapeTests(unittest.TestCase):
    def test_rain_draws_one_bar_per_known_hour(self):
        data = make_forecast()
        hours = list(data.hourly)
        hours[5] = replace(hours[5], rain_probability=None)
        chart = rain_chart(replace(data, hourly=tuple(hours)))
        rects = [s for s in chart_shapes(chart, 434, 210) if isinstance(s, cv.Rect)]
        self.assertEqual(len(rects), 23)

    def test_axis_labels_time_labels_and_data_labels_are_drawn(self):
        chart = temperature_chart(make_forecast())
        texts = [s.value for s in chart_shapes(chart, 434, 210) if isinstance(s, cv.Text)]
        for expected in (*chart.axis.labels, "Now", "Mon", "43°", "20°"):
            self.assertIn(expected, texts)

    def test_dashed_series_use_a_dash_pattern(self):
        chart = build_charts(make_forecast())[ChartKind.FEELS_LIKE]
        paths = [s for s in chart_shapes(chart, 434, 210) if isinstance(s, cv.Path)]
        self.assertTrue(any(p.paint.stroke_dash_pattern for p in paths))  # actual temperature
        self.assertTrue(any(p.paint.gradient is not None for p in paths))  # feels-like area fill

    def test_highlighted_point_uses_the_main_line_colour(self):
        chart = build_charts(make_forecast())[ChartKind.WIND]  # wind (area) + gusts (dashed)
        dots = [s for s in chart_shapes(chart, 434, 210) if isinstance(s, cv.Circle)]
        self.assertEqual({d.paint.color for d in dots}, {ft.Colors.PRIMARY})

    def test_daily_ranges_and_a_half_known_day(self):
        data = make_forecast()
        days = list(data.daily)
        days[2] = replace(days[2], temp_min=None)
        chart = build_charts(replace(data, daily=tuple(days)))[ChartKind.DAILY]
        shapes = chart_shapes(chart, 434, 210)
        self.assertEqual(sum(isinstance(s, cv.Rect) for s in shapes), 4)
        self.assertEqual(sum(isinstance(s, cv.Circle) for s in shapes), 1)  # day 3: high only

    def test_empty_chart_or_no_width_draws_nothing(self):
        empty = temperature_chart(replace(make_forecast(), hourly=()))
        self.assertEqual(chart_shapes(empty, 434, 210), [])
        self.assertEqual(chart_shapes(temperature_chart(make_forecast()), 0, 210), [])


class ChartViewTests(unittest.TestCase):
    def setUp(self):
        self.view = ChartView(210, noop)
        self.charts = build_charts(make_forecast())

    def test_chart_with_tooltips_per_point(self):
        self.view.update(self.charts, ChartKind.RAIN, width=434, dark=True)
        self.assertTrue(self.view.chart.control.visible)
        self.assertFalse(self.view.state_box.visible)
        self.assertEqual(self.view.title.value, "Chance of rain")
        self.assertEqual(self.view.summary.value, self.charts[ChartKind.RAIN].summary)
        hits = self.view.chart.hits.controls
        self.assertEqual([h.tooltip for h in hits], list(self.charts[ChartKind.RAIN].tooltips))
        frame = make_frame(434, 210)
        self.assertAlmostEqual(sum(h.width for h in hits), frame.plot_width)
        self.assertEqual(self.view.chart.hits.left, frame.left)
        self.assertEqual(self.view.chart.canvas.width, 434)

    def test_selected_chip_and_legend(self):
        self.view.update(self.charts, ChartKind.WIND, width=434, dark=True)
        selected = [c.data for c in self.view.chips.controls if c.selected]
        self.assertEqual(selected, [ChartKind.WIND])
        self.assertTrue(self.view.legend.visible)
        self.view.update(self.charts, ChartKind.TEMPERATURE, width=434, dark=True)
        self.assertFalse(self.view.legend.visible)  # one line needs no key

    def test_loading_error_and_no_data_states(self):
        self.view.update({}, ChartKind.TEMPERATURE, width=434, dark=True, loading=True)
        self.assertTrue(self.view.state_box.visible and self.view.state_ring.visible)
        self.assertEqual(self.view.state_text.value, LOADING_TEXT)
        self.assertFalse(self.view.chart.control.visible)
        self.view.update({}, ChartKind.TEMPERATURE, width=434, dark=True, error="No internet connection.")
        self.assertEqual(self.view.state_text.value, "No internet connection.")
        self.assertEqual(self.view.state_icon.icon, ft.Icons.CLOUD_OFF)
        self.assertFalse(self.view.state_ring.visible)
        self.view.update({}, ChartKind.TEMPERATURE, width=434, dark=True)
        self.assertEqual(self.view.state_text.value, NO_DATA_TEXT)

    def test_empty_chart_state(self):
        charts = build_charts(replace(make_forecast(), daily=()))
        self.view.update(charts, ChartKind.DAILY, width=434, dark=True)
        self.assertTrue(self.view.state_box.visible)
        self.assertEqual(self.view.state_text.value, "No daily forecast for this place.")
        self.assertEqual(self.view.chart.canvas.shapes, [])
        self.assertEqual(self.view.chart.hits.controls, [])

    def test_updating_and_stale_notes_keep_the_chart(self):
        self.view.update(self.charts, ChartKind.TEMPERATURE, width=434, dark=True, loading=True)
        self.assertTrue(self.view.chart.control.visible)
        self.assertEqual((self.view.status.visible, self.view.status.value), (True, UPDATING_TEXT))
        self.view.update(self.charts, ChartKind.TEMPERATURE, width=434, dark=True, error="offline")
        self.assertEqual(self.view.status.value, STALE_TEXT)
        self.view.update(self.charts, ChartKind.TEMPERATURE, width=434, dark=True)
        self.assertFalse(self.view.status.visible)


class PanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_chips_call_back_with_their_chart(self):
        picked = []

        async def on_select(kind):
            picked.append(kind)

        panel = WeatherChartsPanel(on_select, noop, noop, noop)
        await panel.view.chips.controls[2].on_select(None)
        await panel.expanded.chips.controls[4].on_select(None)
        self.assertEqual(picked, [ChartKind.RAIN, ChartKind.DAILY])

    def test_widths_follow_the_layout(self):
        panel = WeatherChartsPanel(noop, noop, noop, noop)
        panel.set_width(560, 1280)
        self.assertEqual(panel.width, 560 - 40)
        self.assertEqual(panel.dialog_width, 920)
        panel.set_width(440, 488)
        self.assertEqual(panel.dialog_width, 488 - 2 * (48 + 24))
        panel.update(build_charts(make_forecast()), ChartKind.TEMPERATURE, dark=True)
        self.assertEqual(panel.view.chart.canvas.width, 400)
        self.assertEqual(panel.expanded.chart.canvas.width, panel.dialog_width)

    def test_expand_needs_data(self):
        panel = WeatherChartsPanel(noop, noop, noop, noop)
        panel.update({}, ChartKind.TEMPERATURE, dark=True, loading=True)
        self.assertTrue(panel.expand_button.disabled)
        panel.update(build_charts(make_forecast()), ChartKind.TEMPERATURE, dark=True)
        self.assertFalse(panel.expand_button.disabled)


if __name__ == "__main__":
    unittest.main()
