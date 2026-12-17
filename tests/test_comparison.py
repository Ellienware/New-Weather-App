"""City comparison: table calculations (units, extremes, differences, missing data)
and the selection controller (adding, limits, errors per city)."""

import unittest
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

from fixtures import make_forecast, place_for
from weather_dashboard.config import COMPARE_MAX
from weather_dashboard.controllers.city_loader import CityWeatherLoader
from weather_dashboard.controllers.comparison import FULL_MESSAGE, ComparisonController
from weather_dashboard.errors import EMPTY_CITY_MESSAGE, ErrorKind, WeatherError
from weather_dashboard.models import CityWeather, LoadStatus
from weather_dashboard.presentation.city_summary import build_city_summary
from weather_dashboard.presentation.comparison import build_comparison, difference, extremes
from weather_dashboard.services.weather_cache import WeatherCache
from weather_dashboard.utils.unit_converter import IMPERIAL_UNITS, UnitSettings


def city(name, **current):
    """A ready city whose current conditions are overridden by keyword."""
    data = make_forecast(name)
    if current:
        data = replace(data, current=replace(data.current, **current))
    return CityWeather(data.place, LoadStatus.READY, data)


def row(table, key):
    return next(r for r in table.rows if r.key == key)


class ExtremesTests(unittest.TestCase):
    def test_highest_and_lowest(self):
        self.assertEqual(extremes([Decimal(3), Decimal(9), Decimal(1)]), ({1}, {2}))

    def test_ties_share_the_mark(self):
        self.assertEqual(extremes([Decimal(9), Decimal(1), Decimal(9), Decimal(1)]), ({0, 2}, {1, 3}))

    def test_missing_values_are_skipped(self):
        self.assertEqual(extremes([None, Decimal(5), None, Decimal(2)]), ({1}, {3}))

    def test_nothing_marked_when_not_comparable(self):
        for values in ([], [Decimal(4)], [Decimal(4), None], [Decimal(4), Decimal(4)], [None, None]):
            with self.subTest(values=values):
                self.assertEqual(extremes(values), (frozenset(), frozenset()))

    def test_difference(self):
        self.assertEqual(difference([Decimal("12.3"), None, Decimal("3.4")]), Decimal("8.9"))
        self.assertIsNone(difference([Decimal(1), None]))
        self.assertEqual(difference([Decimal(-5), Decimal(5)]), Decimal(10))


class ComparisonTableTests(unittest.TestCase):
    def test_rows_cover_the_requested_measurements(self):
        table = build_comparison([city("Durban"), city("Tokyo")])
        self.assertEqual([r.label for r in table.rows], [
            "Temperature", "Feels like", "Today's high", "Today's low",
            "Humidity", "Wind", "Rain today", "UV index (max)",
        ])

    def test_values_and_marks(self):
        table = build_comparison([city("Durban", temperature=22.4), city("Tokyo", temperature=13.0),
                                  city("Oslo", temperature=-2.0)])
        temp = row(table, "temperature")
        self.assertEqual(temp.values, ("22°C", "13°C", "-2°C"))
        self.assertEqual((set(temp.highest), set(temp.lowest)), ({0}, {2}))
        self.assertEqual(temp.difference, "24°C")
        self.assertEqual([c.name for c in table.columns], ["Durban", "Tokyo", "Oslo"])

    def test_one_unit_per_row_follows_the_settings(self):
        units = UnitSettings("fahrenheit", "ms", "inch", "hpa", "km")
        table = build_comparison([city("Durban", wind_speed=36.0), city("Tokyo", wind_speed=18.0)], units)
        self.assertEqual(row(table, "temperature").values, ("72°F", "72°F"))
        self.assertEqual(row(table, "wind").values, ("10 m/s", "5 m/s"))
        self.assertEqual(row(table, "wind").difference, "5 m/s")
        self.assertTrue(all(v.endswith(" in") for v in row(table, "precipitation").values))
        self.assertEqual(row(table, "humidity").difference, "0%")  # equal values

    def test_marks_use_the_displayed_values(self):
        # 12.26 and 12.34 km/h both display as "12.3 km/h": no winner should be marked.
        table = build_comparison([city("A", wind_speed=12.26), city("B", wind_speed=12.34)])
        wind = row(table, "wind")
        self.assertEqual(wind.values, ("12.3 km/h", "12.3 km/h"))
        self.assertEqual((wind.highest, wind.lowest), (frozenset(), frozenset()))

    def test_loading_and_failed_cities_do_not_affect_others(self):
        loading = CityWeather(place_for("Lima"), LoadStatus.LOADING)
        failed = CityWeather(place_for("Atlantis"), LoadStatus.ERROR,
                             error=WeatherError("offline", ErrorKind.NETWORK))
        table = build_comparison([city("Durban", temperature=20.0), loading, failed,
                                  city("Tokyo", temperature=10.0)])
        temp = row(table, "temperature")
        self.assertEqual(temp.values, ("20°C", "…", "—", "10°C"))
        self.assertEqual((set(temp.highest), set(temp.lowest)), ({0}, {3}))
        lima, atlantis = table.columns[1], table.columns[2]
        self.assertEqual((lima.status, lima.has_data), (LoadStatus.LOADING, False))
        self.assertEqual((atlantis.message, atlantis.retryable), ("offline", True))

    def test_stale_data_is_still_compared(self):
        offline = WeatherError("offline", ErrorKind.NETWORK)
        stale = replace(city("Durban"), status=LoadStatus.ERROR, error=offline)
        table = build_comparison([stale, city("Tokyo", temperature=30.0)])
        self.assertEqual(row(table, "temperature").values[0], "22°C")
        self.assertTrue(table.columns[0].has_data)

    def test_missing_daily_data_shows_a_dash(self):
        bare = city("Durban")
        bare = replace(bare, data=replace(bare.data, daily=()))
        table = build_comparison([bare, city("Tokyo")])
        self.assertEqual(row(table, "high").values[0], "—")
        self.assertEqual(row(table, "high").highest, frozenset())


class CitySummaryTests(unittest.TestCase):
    def test_ready_card(self):
        view = build_city_summary(city("Durban"))
        self.assertEqual((view.name, view.temp, view.description), ("Durban", "22°C", "Partly cloudy"))
        self.assertEqual(view.high_low, "H 24° · L 15°")
        self.assertEqual((view.status, view.loading, view.failed), ("", False, False))

    def test_follows_temperature_unit(self):
        self.assertEqual(build_city_summary(city("Durban"), IMPERIAL_UNITS).temp, "72°F")

    def test_loading_failed_and_stale_cards(self):
        loading = build_city_summary(CityWeather(place_for("Lima"), LoadStatus.LOADING))
        self.assertEqual((loading.temp, loading.status, loading.loading), ("—", "Loading…", True))
        error = WeatherError("No internet connection.", ErrorKind.NETWORK)
        failed = build_city_summary(CityWeather(place_for("Lima"), LoadStatus.ERROR, error=error))
        self.assertEqual((failed.status, failed.failed, failed.retryable), ("Couldn't load", True, True))
        self.assertEqual(failed.error, "No internet connection.")
        stale = build_city_summary(replace(city("Durban"), status=LoadStatus.ERROR, error=error))
        self.assertEqual((stale.temp, stale.status), ("22°C", "Showing earlier data"))


class ComparisonControllerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.calls = []
        clock = lambda: datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)  # noqa: E731
        self.cache = WeatherCache(self.fetch, clock=clock)
        self.loader = CityWeatherLoader(self.cache, clock=clock)
        self.controller = ComparisonController(self.loader, self.geocode)

    def fetch(self, place):
        self.calls.append(place.name)
        if place.name == "Atlantis":
            raise WeatherError("Server busy", ErrorKind.HTTP)
        return replace(make_forecast(place.name), place=place)

    def geocode(self, name):
        if name == "Nowhere":
            raise WeatherError("Couldn't find a city called “Nowhere”.", ErrorKind.NOT_FOUND)
        return place_for(name)

    async def test_start_preselects_unique_suggestions_and_loads_them(self):
        durban, tokyo = place_for("Durban"), place_for("Tokyo")
        await self.controller.start([durban, tokyo, durban])
        self.assertEqual(self.controller.selected, (durban, tokyo))
        self.assertTrue(self.controller.ready)
        self.assertEqual(sorted(self.calls), ["Durban", "Tokyo"])

    async def test_start_keeps_an_existing_selection(self):
        await self.controller.start([place_for("Durban"), place_for("Tokyo")])
        self.controller.remove(place_for("Tokyo"))
        await self.controller.start([place_for("Lima")])
        self.assertEqual([p.name for p in self.controller.selected], ["Durban"])
        self.assertFalse(self.controller.ready)

    async def test_toggle_adds_and_removes(self):
        lima = place_for("Lima")
        await self.controller.toggle(lima)
        self.assertTrue(self.controller.is_selected(lima))
        await self.controller.toggle(lima)
        self.assertFalse(self.controller.is_selected(lima))

    async def test_limit(self):
        for i in range(COMPARE_MAX):
            await self.controller.select(place_for(f"City{i}"))
        await self.controller.select(place_for("OneTooMany"))
        self.assertEqual(len(self.controller.selected), COMPARE_MAX)
        self.assertEqual(self.controller.message, FULL_MESSAGE)

    async def test_add_any_city_by_name(self):
        await self.controller.add_city("  Lima ")
        self.assertEqual([p.name for p in self.controller.selected], ["Lima"])
        self.assertIsNone(self.controller.message)
        self.assertEqual(self.calls, ["Lima"])

    async def test_add_city_problems_are_reported_inline(self):
        await self.controller.add_city("Durban")
        for name, expected in (("   ", EMPTY_CITY_MESSAGE), ("Nowhere", "Couldn't find"),
                               ("Durban", "already in the comparison")):
            with self.subTest(name=name):
                await self.controller.add_city(name)
                self.assertIn(expected, self.controller.message)
                self.assertFalse(self.controller.adding)
        self.assertEqual([p.name for p in self.controller.selected], ["Durban"])

    async def test_add_city_without_a_geocoder(self):
        controller = ComparisonController(self.loader, None)
        await controller.add_city("Lima")
        self.assertIn("isn't available", controller.message)

    async def test_a_failing_city_does_not_block_the_others(self):
        await self.controller.start([place_for("Durban"), place_for("Atlantis"), place_for("Tokyo")])
        statuses = [e.status for e in self.controller.entries()]
        self.assertEqual(statuses, [LoadStatus.READY, LoadStatus.ERROR, LoadStatus.READY])
        table = build_comparison(self.controller.entries())
        self.assertEqual(row(table, "temperature").values[1], "—")

    async def test_refresh_and_retry_force_new_requests(self):
        await self.controller.start([place_for("Durban"), place_for("Tokyo")])
        self.calls.clear()
        await self.controller.start([])  # reopening: cached, no requests
        self.assertEqual(self.calls, [])
        await self.controller.refresh()
        self.assertEqual(sorted(self.calls), ["Durban", "Tokyo"])
        await self.controller.retry(place_for("Durban"))
        self.assertEqual(self.calls.count("Durban"), 2)


if __name__ == "__main__":
    unittest.main()
