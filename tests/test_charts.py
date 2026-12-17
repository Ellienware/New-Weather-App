"""Chart inputs: every plotted value must come from the forecast (converted and
rounded like its label), with real time labels and no invented data."""

import unittest
from dataclasses import replace

from fixtures import make_forecast
from weather_dashboard.models import DailyForecast, HourlyForecast
from weather_dashboard.presentation.charts import (
    CHART_LABELS,
    RAIN_TICKS,
    ChartKind,
    SeriesStyle,
    build_charts,
    daily_chart,
    feels_like_chart,
    hour_labels,
    nice_axis,
    nice_step,
    rain_chart,
    temperature_chart,
    wind_chart,
)
from weather_dashboard.utils.formatter import day_and_date
from weather_dashboard.utils.unit_converter import IMPERIAL_UNITS, UnitSettings


def with_hours(data, **changes_per_hour):
    """Replace one field for every hour: with_hours(data, wind_speed=[...])."""
    hours = list(data.hourly)
    for field, values in changes_per_hour.items():
        hours = [replace(h, **{field: v}) for h, v in zip(hours, values, strict=True)]
    return replace(data, hourly=tuple(hours))


def series(chart, key):
    return next(s for s in chart.series if s.key == key)


class AxisTests(unittest.TestCase):
    def test_nice_steps(self):
        self.assertEqual([nice_step(x) for x in (0.7, 1, 1.3, 2.2, 4, 7, 23)], [1, 1, 2, 2.5, 5, 10, 25])
        self.assertEqual(nice_step(0.3, minimum=1), 1)
        self.assertEqual(nice_step(0), 1)

    def test_axis_contains_every_value_on_round_ticks(self):
        axis = nice_axis([12, 17, None, 25])
        self.assertLessEqual(axis.low, 12)
        self.assertGreaterEqual(axis.high, 25)
        self.assertEqual(axis.ticks, (10, 15, 20, 25))
        self.assertEqual(axis.labels, ("10", "15", "20", "25"))

    def test_negative_values_and_labels(self):
        axis = nice_axis([-3, 4], label=lambda t: f"{t}°")
        self.assertEqual(axis.ticks[0], -4)
        self.assertEqual(axis.labels[0], "-4°")

    def test_flat_series_gets_room_on_both_sides(self):
        axis = nice_axis([20, 20, 20])
        self.assertLess(axis.low, 20)
        self.assertGreater(axis.high, 20)

    def test_from_zero(self):
        self.assertEqual(nice_axis([12, 31], from_zero=True).low, 0)
        self.assertEqual(nice_axis([0, 0], from_zero=True).ticks, (0, 1))

    def test_no_data_no_axis(self):
        self.assertIsNone(nice_axis([None, None]))
        self.assertIsNone(nice_axis([]))


class TimeLabelTests(unittest.TestCase):
    def test_now_hours_and_midnight(self):
        data = make_forecast()  # hourly 10:00 (current hour) … 09:00 next day
        axis, prefixes, days = hour_labels(data)
        self.assertEqual(axis[:3], ("Now", "11:00", "12:00"))
        self.assertEqual(prefixes[:2], ("Now", "Sun 11:00"))
        self.assertEqual(days, ((14, "Mon"),))
        self.assertEqual((axis[14], prefixes[14]), ("00:00", "Mon 00:00"))

    def test_no_now_when_the_first_hour_is_not_current(self):
        data = make_forecast()
        data = replace(data, current=replace(data.current, time="2026-11-29T08:30"))
        axis, prefixes, _ = hour_labels(data)
        self.assertEqual((axis[0], prefixes[0]), ("10:00", "Sun 10:00"))

    def test_day_and_date(self):
        self.assertEqual(day_and_date("2026-12-03"), "Thu 3 Dec")
        self.assertEqual(day_and_date("soon"), "soon")


class TemperatureChartTests(unittest.TestCase):
    def test_values_are_the_forecast_hours_as_displayed(self):
        data = make_forecast()
        chart = temperature_chart(data)
        values = series(chart, "temperature").values
        self.assertEqual(len(values), len(data.hourly))
        self.assertEqual(values[:3], (20.0, 21.0, 22.0))  # fixture: 10 + hour
        self.assertEqual(chart.count, 24)
        self.assertEqual(len(chart.tooltips), 24)
        self.assertEqual(chart.tooltips[0], "Now\n20°C")

    def test_fahrenheit(self):
        chart = temperature_chart(make_forecast(), IMPERIAL_UNITS)
        self.assertEqual(series(chart, "temperature").values[0], 68.0)
        self.assertEqual(chart.subtitle, "Next 24 hours · °F")
        self.assertTrue(chart.tooltips[0].endswith("68°F"))
        self.assertTrue(all(label.endswith("°") for label in chart.axis.labels))

    def test_values_are_rounded_like_their_labels(self):
        data = with_hours(make_forecast(), temperature=[22.5] + [None] * 23)
        chart = temperature_chart(data)
        self.assertEqual(series(chart, "temperature").values[0], 23.0)  # "23°", half up
        self.assertEqual(chart.tooltips[0], "Now\n23°C")

    def test_high_and_low_are_labelled_and_summarised(self):
        chart = temperature_chart(make_forecast())
        high, low = chart.data_labels
        self.assertEqual((high.index, high.text, high.above), (23, "43°", True))
        self.assertEqual((low.index, low.text, low.above), (0, "20°", False))
        self.assertEqual(chart.summary, "High 43°C at 09:00 · Low 20°C now")

    def test_missing_hours_stay_missing(self):
        temps = [20.0, None, 22.0] + [None] * 21
        chart = temperature_chart(with_hours(make_forecast(), temperature=temps))
        self.assertEqual(series(chart, "temperature").values[:3], (20.0, None, 22.0))
        self.assertEqual(chart.tooltips[1], "Sun 11:00\n—")

    def test_flat_day_has_one_label(self):
        chart = temperature_chart(with_hours(make_forecast(), temperature=[18.0] * 24))
        self.assertEqual(len(chart.data_labels), 1)

    def test_empty(self):
        no_values = with_hours(make_forecast(), temperature=[None] * 24)
        for data in (no_values, replace(make_forecast(), hourly=())):
            with self.subTest(hours=len(data.hourly)):
                chart = temperature_chart(data)
                self.assertTrue(chart.is_empty)
                self.assertIn("No hourly temperatures", chart.empty_message)
                self.assertEqual((chart.series, chart.axis), ((), None))


class FeelsLikeChartTests(unittest.TestCase):
    def test_both_lines_from_the_forecast(self):
        chart = feels_like_chart(make_forecast())
        self.assertEqual(series(chart, "temperature").values[:2], (20.0, 21.0))
        self.assertEqual(series(chart, "feels_like").values[:2], (22.0, 23.0))  # 21.5, 22.5 half up
        self.assertEqual([s.name for s in chart.legend], ["Actual", "Feels like"])
        self.assertEqual(chart.tooltips[0], "Now\nFeels like 22°C\nActual 20°C")
        self.assertLessEqual(chart.axis.low, 20)
        self.assertGreaterEqual(chart.axis.high, 45)

    def test_summary_names_the_widest_gap(self):
        data = with_hours(make_forecast(), temperature=[20.0] * 24,
                          feels_like=[20.0] * 5 + [14.4] + [21.0] * 18)
        chart = feels_like_chart(data)
        self.assertEqual(chart.summary, "Feels up to 6° colder than it is at 15:00")
        self.assertEqual((chart.data_labels[0].index, chart.data_labels[0].above), (5, False))

    def test_same_as_air_temperature(self):
        data = with_hours(make_forecast(), temperature=[20.0] * 24, feels_like=[20.2] * 24)
        chart = feels_like_chart(data)
        self.assertEqual(chart.summary, "Feels the same as the air temperature every hour")
        self.assertEqual(chart.data_labels, ())

    def test_older_saved_forecast_without_feels_like_is_empty(self):
        chart = feels_like_chart(with_hours(make_forecast(), feels_like=[None] * 24))
        self.assertTrue(chart.is_empty)
        self.assertIn("feels-like", chart.empty_message)


class RainChartTests(unittest.TestCase):
    def test_probabilities_as_bars_on_a_fixed_axis(self):
        chart = rain_chart(make_forecast())
        rain = series(chart, "rain")
        self.assertEqual(rain.style, SeriesStyle.BAR)
        self.assertEqual(rain.values[:3], (10.0, 11.0, 12.0))
        self.assertEqual(chart.axis.ticks, RAIN_TICKS)
        self.assertEqual(chart.axis.labels[-1], "100%")
        self.assertEqual(chart.tooltips[0], "Now\n10% chance of rain")

    def test_peak_label(self):
        probabilities = [0, 20, 80, 80, 10] + [0] * 19
        chart = rain_chart(with_hours(make_forecast(), rain_probability=probabilities))
        self.assertEqual(chart.summary, "Most likely at 12:00: 80%")
        self.assertEqual([(lbl.index, lbl.text) for lbl in chart.data_labels], [(2, "80%")])

    def test_dry_day(self):
        chart = rain_chart(with_hours(make_forecast(), rain_probability=[0] * 24))
        self.assertEqual(chart.summary, "0% chance of rain in every hour shown")
        self.assertEqual(chart.data_labels, ())

    def test_out_of_range_values_are_clamped_and_gaps_kept(self):
        chart = rain_chart(with_hours(make_forecast(), rain_probability=[120, -5, None] + [0] * 21))
        self.assertEqual(series(chart, "rain").values[:3], (100.0, 0.0, None))

    def test_empty(self):
        self.assertTrue(rain_chart(with_hours(make_forecast(), rain_probability=[None] * 24)).is_empty)


class WindChartTests(unittest.TestCase):
    def test_speeds_and_gusts(self):
        chart = wind_chart(make_forecast())
        self.assertEqual(series(chart, "wind").values[:3], (20.0, 21.5, 5.0))
        self.assertEqual(series(chart, "gusts").values[:3], (34.0, 36.5, 9.0))
        self.assertEqual(chart.axis.low, 0)
        self.assertEqual(chart.tooltips[0], "Now\nWind 20 km/h\nGusts 34 km/h")
        self.assertEqual(chart.summary, "Strongest 21.5 km/h at 11:00 · gusts up to 36.5 km/h")

    def test_other_units_are_converted_and_rounded_like_labels(self):
        units = UnitSettings(wind_speed="ms")
        chart = wind_chart(make_forecast(), units)
        self.assertEqual(series(chart, "wind").values[0], 5.6)  # 20 km/h = 5.555… m/s
        self.assertEqual(chart.subtitle, "Next 24 hours · m/s")
        self.assertIn("Wind 5.6 m/s", chart.tooltips[0])
        mph = wind_chart(make_forecast(), IMPERIAL_UNITS)
        self.assertEqual(series(mph, "wind").values[0], 12.4)

    def test_no_gust_data_means_no_gust_line(self):
        chart = wind_chart(with_hours(make_forecast(), wind_gusts=[None] * 24))
        self.assertEqual([s.key for s in chart.series], ["wind"])
        self.assertNotIn("Gusts", chart.tooltips[0])
        self.assertNotIn("gusts", chart.summary)

    def test_empty(self):
        self.assertIn("wind", wind_chart(with_hours(make_forecast(), wind_speed=[None] * 24)).empty_message)


class DailyChartTests(unittest.TestCase):
    def test_lows_and_highs_per_day(self):
        data = make_forecast()
        chart = daily_chart(data)
        self.assertEqual(chart.x_labels, ("Today", "Mon", "Tue", "Wed", "Thu"))
        self.assertEqual(series(chart, "high").values, (24.0, 22.0, 20.0, 5.0, 18.0))
        self.assertEqual(series(chart, "low").values, (15.0, 14.0, 13.0, -1.0, 11.0))
        self.assertTrue(all(s.style is SeriesStyle.RANGE for s in chart.series))
        self.assertEqual(chart.tooltips[1], "Mon 30 Nov\nHigh 22°C\nLow 14°C\nRain 30%")
        self.assertEqual(chart.summary, "Warmest: Today, 24°C · coolest: Wed, -1°C")
        self.assertEqual(len(chart.data_labels), 10)
        self.assertEqual(chart.legend, ())

    def test_a_day_missing_one_end_is_not_filled_in(self):
        data = make_forecast()
        days = list(data.daily)
        days[1] = replace(days[1], temp_max=None)
        chart = daily_chart(replace(data, daily=tuple(days)))
        self.assertIsNone(series(chart, "high").values[1])
        self.assertEqual(series(chart, "low").values[1], 14.0)
        self.assertEqual(len(chart.data_labels), 9)

    def test_fahrenheit_and_empty(self):
        self.assertEqual(series(daily_chart(make_forecast(), IMPERIAL_UNITS), "high").values[0], 76.0)
        empty = replace(make_forecast(), daily=(DailyForecast("2026-11-29"),))
        self.assertTrue(daily_chart(empty).is_empty)


class BuildChartsTests(unittest.TestCase):
    def test_all_charts_in_switcher_order(self):
        charts = build_charts(make_forecast())
        self.assertEqual(list(charts), list(CHART_LABELS))
        self.assertEqual(list(charts), [ChartKind.TEMPERATURE, ChartKind.FEELS_LIKE, ChartKind.RAIN,
                                        ChartKind.WIND, ChartKind.DAILY])
        self.assertTrue(all(not c.is_empty for c in charts.values()))

    def test_every_chart_lines_up_labels_tooltips_and_values(self):
        for chart in build_charts(make_forecast(), IMPERIAL_UNITS).values():
            with self.subTest(chart=chart.kind):
                self.assertEqual(len(chart.tooltips), chart.count)
                for s in chart.series:
                    self.assertEqual(len(s.values), chart.count)
                known = [v for s in chart.series for v in s.values if v is not None]
                self.assertTrue(chart.axis.low <= min(known) and max(known) <= chart.axis.high)
                for label in chart.data_labels:
                    self.assertLess(label.index, chart.count)

    def test_no_forecast_hours_at_all(self):
        data = replace(make_forecast(), hourly=(), daily=())
        charts = build_charts(data)
        self.assertTrue(all(c.is_empty for c in charts.values()))

    def test_one_hour_forecast(self):
        data = replace(make_forecast(), hourly=(HourlyForecast("2026-11-29T10:00", 20.0, 5, 0),))
        chart = temperature_chart(data)
        self.assertEqual(chart.subtitle, "Next hour · °C")
        self.assertEqual(chart.count, 1)


if __name__ == "__main__":
    unittest.main()
