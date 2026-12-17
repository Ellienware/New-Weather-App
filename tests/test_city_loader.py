"""Loading several cities with independent states, caching, back-off and races."""

import asyncio
import threading
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from fixtures import make_forecast, place_for
from weather_dashboard.controllers.city_loader import CityWeatherLoader
from weather_dashboard.errors import ErrorKind, WeatherError
from weather_dashboard.models import LoadStatus
from weather_dashboard.services.weather_cache import WeatherCache


class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


class LoaderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = Clock()
        self.calls = []
        self.failing = {"Atlantis"}
        self.changes = 0
        self.cache = WeatherCache(self.fetch, clock=self.clock)
        self.loader = CityWeatherLoader(self.cache, on_change=self.changed, clock=self.clock)

    def changed(self):
        self.changes += 1

    def fetch(self, place):
        self.calls.append(place.name)
        if place.name in self.failing:
            raise WeatherError("No internet connection.", ErrorKind.NETWORK)
        if place.name == "Boom":
            raise RuntimeError("bug")
        return replace(make_forecast(place.name), place=place)

    async def test_each_city_succeeds_or_fails_on_its_own(self):
        places = [place_for(n) for n in ("Durban", "Atlantis", "Tokyo")]
        await self.loader.load(places)
        durban, atlantis, tokyo = self.loader.entries(places)
        self.assertEqual((durban.status, tokyo.status), (LoadStatus.READY, LoadStatus.READY))
        self.assertEqual(atlantis.status, LoadStatus.ERROR)
        self.assertEqual(atlantis.error.kind, ErrorKind.NETWORK)
        self.assertIsNone(atlantis.data)

    async def test_unexpected_errors_become_friendly_errors(self):
        with self.assertLogs("weather_dashboard.controllers.city_loader", level="ERROR"):
            await self.loader.load([place_for("Boom")])
        entry = self.loader.entry(place_for("Boom"))
        self.assertEqual(entry.status, LoadStatus.ERROR)
        self.assertIn("unexpected", str(entry.error))

    async def test_cached_cities_appear_without_a_request_or_loading_state(self):
        durban = place_for("Durban")
        await self.loader.load([durban])
        statuses = []
        loader = CityWeatherLoader(self.cache, on_change=lambda: statuses.append(loader.entry(durban).status))
        await loader.load([durban])
        self.assertEqual(self.calls, ["Durban"])
        self.assertEqual(statuses, [LoadStatus.READY])

    async def test_failed_refresh_keeps_the_earlier_data(self):
        durban = place_for("Durban")
        await self.loader.load([durban])
        good = self.loader.entry(durban).data
        self.failing.add("Durban")
        await self.loader.load([durban], force=True)
        entry = self.loader.entry(durban)
        self.assertEqual(entry.status, LoadStatus.ERROR)
        self.assertIs(entry.data, good)
        self.assertTrue(entry.is_stale)

    async def test_failing_cities_are_not_retried_on_every_tick(self):
        atlantis = place_for("Atlantis")
        await self.loader.load([atlantis])
        for _ in range(5):  # the 30 s ticker
            self.clock.now += timedelta(seconds=30)
            await self.loader.load([atlantis])
        self.assertEqual(self.calls, ["Atlantis"])
        self.clock.now += timedelta(minutes=5)
        await self.loader.load([atlantis])
        self.assertEqual(self.calls, ["Atlantis", "Atlantis"])

    async def test_retry_button_ignores_the_back_off(self):
        atlantis = place_for("Atlantis")
        await self.loader.load([atlantis])
        await self.loader.load([atlantis], force=True)
        self.assertEqual(self.calls, ["Atlantis", "Atlantis"])

    async def test_a_newer_load_wins_over_a_slower_older_one(self):
        release = threading.Event()
        calls = []

        def fetch(place):
            calls.append(place.name)
            if len(calls) == 1:
                release.wait(timeout=5)
                old = make_forecast("Old")
                return replace(old, place=place, current=replace(old.current, temperature=-99.0))
            return replace(make_forecast("New"), place=place)

        class Uncached:  # no coalescing, so both requests really run
            def peek(self, place):
                return None

            def get(self, place, force=False):
                return fetch(place)

            def remember(self, data):
                return data

        loader = CityWeatherLoader(Uncached())
        durban = place_for("Durban")
        slow = asyncio.create_task(loader.load([durban], force=True))
        await asyncio.sleep(0.05)
        await loader.load([durban], force=True)
        release.set()
        await slow
        entry = loader.entry(durban)
        self.assertEqual(entry.status, LoadStatus.READY)
        self.assertNotEqual(entry.data.current.temperature, -99.0)
        self.assertIs(entry.data.place, durban)
        self.assertEqual(len(calls), 2)

    async def test_requests_run_in_parallel_up_to_the_limit(self):
        running, peak, lock = [0], [0], threading.Lock()

        def fetch(place):
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            threading.Event().wait(0.05)
            with lock:
                running[0] -= 1
            return replace(make_forecast(place.name), place=place)

        loader = CityWeatherLoader(WeatherCache(fetch), max_parallel=2)
        await loader.load([place_for(n) for n in ("A", "B", "C", "D", "E")])
        self.assertEqual(peak[0], 2)

    async def test_adopt_shares_the_main_views_data_without_a_request(self):
        data = make_forecast("Durban")
        self.loader.adopt(data)
        self.assertIs(self.loader.entry(data.place).data, data)
        await self.loader.load([data.place])  # the favourite card asks: answered from cache
        self.assertEqual(self.calls, [])

    async def test_forget_drops_cities_no_longer_shown(self):
        places = [place_for("Durban"), place_for("Tokyo")]
        await self.loader.load(places)
        self.loader.forget(keep=places[:1])
        self.assertEqual(self.loader.entry(places[1]).status, LoadStatus.IDLE)
        self.assertEqual(self.loader.entry(places[0]).status, LoadStatus.READY)

    async def test_nothing_to_load_is_fine(self):
        await self.loader.load([])
        self.assertEqual(self.changes, 0)


if __name__ == "__main__":
    unittest.main()
