"""The shared per-place weather cache: TTL, forcing, failures, eviction and
coalescing concurrent requests."""

import threading
import time
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from fixtures import make_forecast, place_for
from weather_dashboard.errors import ErrorKind, WeatherError
from weather_dashboard.services.weather_cache import WeatherCache


class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


class WeatherCacheTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.calls = []

    def fetch(self, place):
        self.calls.append(place.name)
        return replace(make_forecast(place.name), place=place)

    def cache(self, **kwargs):
        return WeatherCache(self.fetch, ttl=timedelta(minutes=15), clock=self.clock, **kwargs)

    def test_second_request_within_ttl_is_free(self):
        cache, durban = self.cache(), place_for("Durban")
        first = cache.get(durban)
        self.assertIs(cache.get(durban), first)
        self.assertIs(cache.peek(durban), first)
        self.assertEqual(self.calls, ["Durban"])

    def test_expired_data_is_fetched_again(self):
        cache, durban = self.cache(), place_for("Durban")
        cache.get(durban)
        self.clock.now += timedelta(minutes=15)
        self.assertIsNone(cache.peek(durban))
        cache.get(durban)
        self.assertEqual(self.calls, ["Durban", "Durban"])

    def test_force_always_fetches(self):
        cache, durban = self.cache(), place_for("Durban")
        cache.get(durban)
        cache.get(durban, force=True)
        self.assertEqual(self.calls, ["Durban", "Durban"])

    def test_places_are_cached_separately(self):
        cache = self.cache()
        cache.get(place_for("Durban"))
        cache.get(place_for("Tokyo"))
        cache.get(place_for("Durban"))
        self.assertEqual(self.calls, ["Durban", "Tokyo"])

    def test_failures_are_not_cached(self):
        attempts = []

        def flaky(place):
            attempts.append(place.name)
            if len(attempts) == 1:
                raise WeatherError("offline", ErrorKind.NETWORK)
            return make_forecast(place.name)

        cache = WeatherCache(flaky, clock=self.clock)
        with self.assertRaises(WeatherError):
            cache.get(place_for("Durban"))
        self.assertIsNone(cache.peek(place_for("Durban")))
        cache.get(place_for("Durban"))
        self.assertEqual(len(attempts), 2)

    def test_remember_shares_data_loaded_elsewhere(self):
        cache = self.cache()
        data = make_forecast("Durban")
        self.assertIs(cache.remember(data), data)
        self.assertIs(cache.get(data.place), data)
        self.assertEqual(self.calls, [])

    def test_least_recently_stored_is_evicted(self):
        cache = self.cache(max_entries=2)
        for name in ("A", "B", "C"):
            cache.get(place_for(name))
        self.assertIsNone(cache.peek(place_for("A")))
        self.assertIsNotNone(cache.peek(place_for("C")))
        with self.assertRaises(ValueError):
            self.cache(max_entries=0)

    def test_forget(self):
        cache = self.cache()
        cache.get(place_for("A"))
        cache.get(place_for("B"))
        cache.forget(place_for("A"))
        self.assertIsNone(cache.peek(place_for("A")))
        self.assertIsNotNone(cache.peek(place_for("B")))
        cache.forget()
        self.assertIsNone(cache.peek(place_for("B")))

    def test_concurrent_requests_for_one_place_make_one_call(self):
        release, started = threading.Event(), threading.Event()
        calls = []

        def slow(place):
            calls.append(place.name)
            started.set()
            release.wait(timeout=5)
            return make_forecast(place.name)

        cache = WeatherCache(slow)
        results = []
        threads = [threading.Thread(target=lambda: results.append(cache.get(place_for("Durban"))))
                   for _ in range(5)]
        for thread in threads:
            thread.start()
        started.wait(timeout=5)
        time.sleep(0.05)  # let the others queue up behind the first
        release.set()
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(calls, ["Durban"])
        self.assertEqual(len(results), 5)
        self.assertTrue(all(r is results[0] for r in results))

    def test_forced_refreshes_at_the_same_moment_also_coalesce(self):
        release, started = threading.Event(), threading.Event()
        calls = []

        def slow(place):
            calls.append(place.name)
            started.set()
            release.wait(timeout=5)
            return make_forecast(place.name)

        cache = WeatherCache(slow)
        first = threading.Thread(target=lambda: cache.get(place_for("Durban"), force=True))
        first.start()
        started.wait(timeout=5)
        second = threading.Thread(target=lambda: cache.get(place_for("Durban"), force=True))
        second.start()
        time.sleep(0.05)
        release.set()
        first.join(timeout=5)
        second.join(timeout=5)
        self.assertEqual(calls, ["Durban"])


if __name__ == "__main__":
    unittest.main()
