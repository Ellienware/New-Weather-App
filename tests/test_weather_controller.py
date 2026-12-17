import json
import threading
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from fixtures import make_forecast
from weather_dashboard.config import FAVORITES_MAX, RECENTS_MAX
from weather_dashboard.controllers.weather_controller import ERROR, LOADING, READY, WeatherController
from weather_dashboard.errors import EMPTY_CITY_MESSAGE, ErrorKind, WeatherError
from weather_dashboard.models import AirQuality, Place
from weather_dashboard.services.preferences import MemoryPreferences
from weather_dashboard.utils.unit_converter import IMPERIAL_UNITS, METRIC_UNITS, PressureUnit, UnitSettings


def make_controller(fetch, prefs=None):
    states = []
    controller = WeatherController(
        fetch=fetch, on_change=lambda s: states.append(s), prefs=prefs or MemoryPreferences()
    )
    return controller, states


class ControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_success_goes_loading_then_ready_and_saves_city(self):
        prefs = MemoryPreferences()
        controller, states = make_controller(lambda city: make_forecast(city), prefs)
        await controller.search("London")
        self.assertEqual([s.status for s in states], [LOADING, READY])
        self.assertEqual(controller.state.forecast.place.name, "London")
        self.assertEqual(await prefs.get("city"), "London")

    async def test_empty_search_is_an_input_error_and_keeps_data(self):
        calls = []
        controller, _ = make_controller(lambda city: calls.append(city) or make_forecast(city))
        await controller.search("Durban")
        await controller.search("   ")
        self.assertEqual(controller.state.status, ERROR)
        self.assertEqual(controller.state.error.kind, ErrorKind.INPUT)
        self.assertIsNotNone(controller.state.forecast)
        self.assertEqual(calls, ["Durban"])

    async def test_failed_search_for_another_city_clears_stale_data(self):
        def fetch(city):
            if city == "Zzz":
                raise WeatherError("not found", ErrorKind.NOT_FOUND)
            return make_forecast(city)

        controller, _ = make_controller(fetch)
        await controller.search("Durban")
        await controller.search("Zzz")
        self.assertEqual(controller.state.status, ERROR)
        self.assertIsNone(controller.state.forecast)
        self.assertEqual(controller.state.city, "Durban")  # last good city is kept

    async def test_refresh_after_failed_search_reloads_the_last_good_city(self):
        seen = []

        def fetch(city):
            seen.append(city)
            if city == "Zzz":
                raise WeatherError("not found", ErrorKind.NOT_FOUND)
            return make_forecast(city)

        controller, _ = make_controller(fetch)
        await controller.search("Durban")
        await controller.search("Zzz")
        await controller.refresh()
        self.assertEqual(seen, ["Durban", "Zzz", "Durban"])
        self.assertEqual(controller.state.status, READY)

    async def test_network_error_on_same_city_keeps_old_data_visible(self):
        fail = {"on": False}

        def fetch(city):
            if fail["on"]:
                raise WeatherError("offline", ErrorKind.NETWORK)
            return make_forecast(city)

        controller, _ = make_controller(fetch)
        await controller.search("Durban")
        fail["on"] = True
        await controller.refresh()
        self.assertEqual(controller.state.status, ERROR)
        self.assertIsNotNone(controller.state.forecast)

    async def test_retry_repeats_the_last_attempt(self):
        attempts = []

        def fetch(city):
            attempts.append(city)
            if len(attempts) == 1:
                raise WeatherError("offline", ErrorKind.NETWORK)
            return make_forecast(city)

        controller, _ = make_controller(fetch)
        await controller.search("Tokyo")
        self.assertEqual(controller.state.status, ERROR)
        await controller.retry()
        self.assertEqual(attempts, ["Tokyo", "Tokyo"])
        self.assertEqual(controller.state.status, READY)

    async def test_slow_old_request_cannot_overwrite_a_newer_one(self):
        release = threading.Event()

        def fetch(city):
            if city == "Slow":
                release.wait(timeout=5)
            return make_forecast(city)

        controller, _ = make_controller(fetch)
        import asyncio

        slow = asyncio.create_task(controller.search("Slow"))
        await asyncio.sleep(0.05)
        await controller.search("Fast")
        release.set()
        await slow
        self.assertEqual(controller.state.forecast.place.name, "Fast")
        self.assertEqual(controller.state.status, READY)

    async def test_duplicate_search_while_loading_makes_one_request(self):
        import asyncio

        release = threading.Event()
        calls = []

        def fetch(city):
            calls.append(city)
            release.wait(timeout=5)
            return make_forecast(city)

        controller, _ = make_controller(fetch)
        first = asyncio.create_task(controller.search("Durban"))
        await asyncio.sleep(0.05)
        await controller.search(" durban ")  # double click / Enter + button
        await controller.refresh()
        release.set()
        await first
        self.assertEqual(calls, ["Durban"])
        self.assertEqual(controller.state.status, READY)

    async def test_a_different_city_while_loading_still_goes_ahead(self):
        import asyncio

        release = threading.Event()
        calls = []

        def fetch(city):
            calls.append(city)
            if city == "Durban":
                release.wait(timeout=5)
            return make_forecast(city)

        controller, _ = make_controller(fetch)
        first = asyncio.create_task(controller.search("Durban"))
        await asyncio.sleep(0.05)
        await controller.search("Tokyo")
        release.set()
        await first
        self.assertEqual(calls, ["Durban", "Tokyo"])
        self.assertEqual(controller.state.forecast.place.name, "Tokyo")

    async def test_same_city_can_be_loaded_again_once_finished(self):
        calls = []
        controller, _ = make_controller(lambda c: calls.append(c) or make_forecast(c))
        await controller.search("Durban")
        await controller.search("Durban")
        self.assertEqual(calls, ["Durban", "Durban"])

    async def test_empty_search_uses_the_shared_message(self):
        controller, _ = make_controller(lambda c: make_forecast(c))
        await controller.search(None)
        self.assertEqual(str(controller.state.error), EMPTY_CITY_MESSAGE)

    async def test_unexpected_exception_becomes_a_friendly_error(self):
        def fetch(city):
            raise RuntimeError("boom")

        controller, _ = make_controller(fetch)
        with self.assertLogs("weather_dashboard.controllers.weather_controller", level="ERROR"):
            await controller.search("Durban")
        self.assertEqual(controller.state.status, ERROR)
        self.assertIn("unexpected", str(controller.state.error))

    async def test_units_are_saved_and_restored(self):
        prefs = MemoryPreferences()
        controller, _ = make_controller(lambda c: make_forecast(c), prefs)
        await controller.set_units(IMPERIAL_UNITS)
        self.assertEqual(controller.state.units, IMPERIAL_UNITS)

        fresh, _ = make_controller(lambda c: make_forecast(c), prefs)
        await fresh.restore()
        self.assertEqual(fresh.state.units, IMPERIAL_UNITS)

    async def test_restore_ignores_bad_saved_values(self):
        prefs = MemoryPreferences({"units": "kelvin", "city": 42})
        controller, _ = make_controller(lambda c: make_forecast(c), prefs)
        city = await controller.restore()
        self.assertEqual(controller.state.units, METRIC_UNITS)
        self.assertEqual(city, "Durban")

    async def test_restore_returns_saved_city(self):
        controller, _ = make_controller(lambda c: make_forecast(c), MemoryPreferences({"city": "Tokyo"}))
        self.assertEqual(await controller.restore(), "Tokyo")


class AirQualityControllerTests(unittest.IsolatedAsyncioTestCase):
    AIR = AirQuality(us_aqi=42, pm2_5=8.4, pm10=15.0)

    def make(self, fetch_air, fetch=None):
        states = []
        controller = WeatherController(
            fetch=fetch or (lambda city: make_forecast(city)),
            on_change=states.append,
            prefs=MemoryPreferences(),
            fetch_air=fetch_air,
        )
        return controller, states

    async def test_forecast_is_shown_first_then_air_quality_is_added(self):
        controller, states = self.make(lambda place: self.AIR)
        await controller.search("Durban")
        self.assertEqual([s.status for s in states], [LOADING, READY, READY])
        self.assertIsNone(states[1].forecast.air_quality)  # weather never waits for AQI
        self.assertEqual([s.air_status for s in states[1:]], [LOADING, READY])
        self.assertEqual(controller.state.forecast.air_quality, self.AIR)

    async def test_air_quality_failure_is_silent(self):
        for failure in (WeatherError("down", ErrorKind.HTTP), RuntimeError("boom")):
            with self.subTest(failure=type(failure).__name__):
                def fetch_air(place, failure=failure):
                    raise failure

                controller, states = self.make(fetch_air)
                await controller.search("Durban")
                self.assertEqual(controller.state.status, READY)
                self.assertIsNone(controller.state.error)
                self.assertIsNone(controller.state.forecast.air_quality)
                # the weather is READY throughout; only the air-quality part says ERROR
                self.assertEqual([s.status for s in states], [LOADING, READY, READY])
                self.assertEqual([s.air_status for s in states[1:]], [LOADING, ERROR])

    async def test_late_air_quality_for_an_old_search_is_dropped(self):
        import asyncio

        release = threading.Event()

        def fetch_air(place):
            if place.name == "Durban":
                release.wait(timeout=5)
                return AirQuality(us_aqi=999)
            return self.AIR

        controller, _ = self.make(fetch_air)
        first = asyncio.create_task(controller.search("Durban"))
        await asyncio.sleep(0.05)  # Durban forecast shown, its AQI still loading
        await controller.search("Tokyo")
        release.set()
        await first
        self.assertEqual(controller.state.forecast.place.name, "Tokyo")
        self.assertEqual(controller.state.forecast.air_quality, self.AIR)

    async def test_refresh_keeps_the_last_reading_until_the_new_one_arrives(self):
        readings = iter([self.AIR, AirQuality(us_aqi=77)])
        controller, states = self.make(lambda place: next(readings))
        await controller.search("Durban")
        states.clear()
        await controller.refresh()
        self.assertEqual(states[1].forecast.air_quality, self.AIR)  # carried over, no flicker
        self.assertEqual(controller.state.forecast.air_quality.us_aqi, 77)

    async def test_failed_refresh_does_not_keep_a_stale_reading(self):
        calls = {"n": 0}

        def fetch_air(place):
            calls["n"] += 1
            if calls["n"] > 1:
                raise WeatherError("down", ErrorKind.NETWORK)
            return self.AIR

        controller, _ = self.make(fetch_air)
        await controller.search("Durban")
        await controller.refresh()
        self.assertIsNone(controller.state.forecast.air_quality)

    async def test_new_city_does_not_inherit_another_citys_reading(self):
        readings = iter([self.AIR])

        def fetch_air(place):
            return next(readings, None) if place.name == "Durban" else AirQuality(us_aqi=5)

        controller, states = self.make(fetch_air)
        await controller.search("Durban")
        states.clear()
        await controller.search("Tokyo")
        self.assertIsNone(states[1].forecast.air_quality)
        self.assertEqual(controller.state.forecast.air_quality.us_aqi, 5)


ONTARIO = Place("London", "Canada", 42.98, -81.23, "Ontario")


def fetch_any(target):
    """Fake fetch for typed names *and* exact places."""
    if isinstance(target, Place):
        return replace(make_forecast(target.name), place=target)
    return make_forecast(target)


class PlacesControllerTests(unittest.IsolatedAsyncioTestCase):
    def make(self, prefs=None, fetch=fetch_any, search_places=None):
        states = []
        controller = WeatherController(
            fetch=fetch, on_change=states.append, prefs=prefs or MemoryPreferences(),
            search_places=search_places,
        )
        return controller, states

    # -- exact places ---------------------------------------------------------
    async def test_open_place_fetches_that_exact_place_and_refresh_keeps_it(self):
        seen = []
        controller, _ = self.make(fetch=lambda t: seen.append(t) or fetch_any(t))
        await controller.open_place(ONTARIO)
        await controller.refresh()
        self.assertEqual(seen, [ONTARIO, ONTARIO])  # never re-geocoded as "London"
        self.assertEqual(controller.state.city, "London")
        self.assertEqual(controller.state.forecast.place.admin1, "Ontario")

    async def test_failed_exact_place_keeps_other_citys_data_hidden(self):
        def fetch(target):
            if isinstance(target, Place):
                raise WeatherError("offline", ErrorKind.NETWORK)
            return fetch_any(target)

        controller, _ = self.make(fetch=fetch)
        await controller.search("Durban")
        await controller.open_place(ONTARIO)
        self.assertEqual(controller.state.status, ERROR)
        self.assertIsNone(controller.state.forecast)
        await controller.retry()  # retries the place, not Durban
        self.assertEqual(controller.state.status, ERROR)

    # -- recents ------------------------------------------------------------------
    async def test_recents_are_newest_first_unique_and_capped(self):
        prefs = MemoryPreferences()
        controller, _ = self.make(prefs)
        for city in ("Durban", "Tokyo", "London", "Durban", "A", "B", "C"):
            await controller.search(city)
        names = [p.name for p in controller.state.recents]
        self.assertEqual(names, ["C", "B", "A", "Durban", "London"])
        self.assertEqual(len(json.loads(await prefs.get("recents"))), RECENTS_MAX)

    async def test_failed_searches_are_not_recents(self):
        def fetch(target):
            if target == "Zzz":
                raise WeatherError("not found", ErrorKind.NOT_FOUND)
            return fetch_any(target)

        controller, _ = self.make(fetch=fetch)
        await controller.search("Durban")
        await controller.search("Zzz")
        self.assertEqual([p.name for p in controller.state.recents], ["Durban"])

    async def test_forget_recent(self):
        prefs = MemoryPreferences()
        controller, _ = self.make(prefs)
        await controller.search("Durban")
        await controller.search("Tokyo")
        await controller.forget_recent(controller.state.recents[1])
        self.assertEqual([p.name for p in controller.state.recents], ["Tokyo"])
        self.assertEqual(len(json.loads(await prefs.get("recents"))), 1)

    # -- favourites ---------------------------------------------------------------
    async def test_toggle_favorite_adds_removes_and_saves(self):
        prefs = MemoryPreferences()
        controller, _ = self.make(prefs)
        self.assertFalse(await controller.toggle_favorite())  # nothing on screen yet
        await controller.open_place(ONTARIO)
        self.assertTrue(await controller.toggle_favorite())
        self.assertTrue(controller.state.is_favorite(ONTARIO))
        saved = json.loads(await prefs.get("favorites"))
        self.assertEqual(saved[0]["admin1"], "Ontario")
        self.assertFalse(await controller.toggle_favorite())
        self.assertEqual(controller.state.favorites, ())

    async def test_favorites_are_capped(self):
        controller, _ = self.make()
        places = [Place(f"P{i}", "", float(i), float(i)) for i in range(FAVORITES_MAX + 1)]
        for place in places:
            await controller.toggle_favorite(place)
        self.assertEqual(len(controller.state.favorites), FAVORITES_MAX)
        self.assertTrue(controller.state.favorites_full)
        self.assertFalse(controller.state.is_favorite(places[-1]))
        await controller.toggle_favorite(places[0])  # removing still works when full
        self.assertFalse(controller.state.favorites_full)

    async def test_add_and_remove_favourites_explicitly(self):
        prefs = MemoryPreferences()
        controller, _ = self.make(prefs)
        self.assertFalse(await controller.add_favorite())  # nothing on screen
        self.assertTrue(await controller.add_favorite(ONTARIO))
        self.assertTrue(await controller.add_favorite(ONTARIO))  # already there: still saved, once
        self.assertEqual(controller.state.favorites, (ONTARIO,))
        await controller.remove_favorite(ONTARIO)
        await controller.remove_favorite(ONTARIO)  # removing twice is harmless
        self.assertEqual(json.loads(await prefs.get("favorites")), [])

    async def test_same_location_under_another_name_is_a_duplicate(self):
        controller, _ = self.make()
        await controller.add_favorite(ONTARIO)
        await controller.add_favorite(replace(ONTARIO, name="London, ON"))
        self.assertEqual(len(controller.state.favorites), 1)
        self.assertTrue(controller.state.is_favorite(replace(ONTARIO, name="London, ON")))

    async def test_full_list_refuses_new_favourites(self):
        controller, _ = self.make()
        for i in range(FAVORITES_MAX):
            await controller.add_favorite(Place(f"P{i}", "", float(i), float(i)))
        self.assertFalse(await controller.add_favorite(ONTARIO))
        self.assertEqual(len(controller.state.favorites), FAVORITES_MAX)

    async def test_reordering_is_saved_and_restored(self):
        prefs = MemoryPreferences()
        controller, _ = self.make(prefs)
        a, b, c = (Place(n, "", float(i), float(i)) for i, n in enumerate("ABC"))
        for place in (a, b, c):
            await controller.add_favorite(place)
        await controller.move_favorite(2, 0)  # drag C to the top
        self.assertEqual(controller.state.favorites, (c, a, b))
        await controller.move_favorite_by(c, +1)  # "Move down"
        self.assertEqual(controller.state.favorites, (a, c, b))
        await controller.move_favorite_by(a, -1)  # already first: no change
        await controller.move_favorite(9, 0)  # invalid drag: no change
        self.assertEqual(controller.state.favorites, (a, c, b))

        restarted, _ = self.make(prefs)
        await restarted.restore()
        self.assertEqual(restarted.state.favorites, (a, c, b))

    async def test_unchanged_favourites_are_not_rewritten(self):
        writes = []

        class CountingPrefs(MemoryPreferences):
            async def set(self, key, value):
                writes.append(key)
                await super().set(key, value)

        controller, _ = self.make(CountingPrefs())
        await controller.add_favorite(ONTARIO)
        await controller.add_favorite(ONTARIO)
        await controller.move_favorite(0, 0)
        self.assertEqual(writes.count("favorites"), 1)

    # -- restore ------------------------------------------------------------------
    async def test_restore_reads_favorites_and_recents(self):
        prefs = MemoryPreferences({
            "favorites": json.dumps([ONTARIO.to_dict(), ONTARIO.to_dict(), {"name": "bad"}]),
            "recents": json.dumps([Place(f"R{i}", "", i, i).to_dict() for i in range(9)]),
        })
        controller, _ = self.make(prefs)
        await controller.restore()
        self.assertEqual(controller.state.favorites, (ONTARIO,))  # duplicate + invalid dropped
        self.assertEqual(len(controller.state.recents), RECENTS_MAX)

    async def test_restore_survives_garbage(self):
        for bad in ("not json", "{}", "42", 42, None):
            with self.subTest(bad=bad):
                controller, _ = self.make(MemoryPreferences({"favorites": bad, "recents": bad, "place": bad}))
                self.assertEqual(await controller.restore(), "Durban")
                self.assertEqual((controller.state.favorites, controller.state.recents), ((), ()))

    async def test_last_exact_place_is_reopened_exactly(self):
        prefs = MemoryPreferences()
        first, _ = self.make(prefs)
        await first.open_place(ONTARIO)

        seen = []
        again, _ = self.make(prefs, fetch=lambda t: seen.append(t) or fetch_any(t))
        self.assertEqual(await again.restore(), "London")
        await again.load_initial()
        self.assertEqual(seen, [ONTARIO])

    async def test_older_saves_with_only_a_city_name_still_work(self):
        seen = []
        controller, _ = self.make(MemoryPreferences({"city": "Tokyo"}),
                                  fetch=lambda t: seen.append(t) or fetch_any(t))
        await controller.restore()
        await controller.load_initial()
        self.assertEqual(seen, ["Tokyo"])

    async def test_saved_place_for_a_different_city_name_is_ignored(self):
        prefs = MemoryPreferences({"city": "Tokyo", "place": json.dumps([ONTARIO.to_dict()])})
        seen = []
        controller, _ = self.make(prefs, fetch=lambda t: seen.append(t) or fetch_any(t))
        await controller.restore()
        await controller.load_initial()
        self.assertEqual(seen, ["Tokyo"])

    # -- suggestions --------------------------------------------------------------
    async def test_suggestions_appear_and_short_queries_clear_them(self):
        queries = []
        controller, _ = self.make(search_places=lambda q: queries.append(q) or (ONTARIO,))
        await controller.suggest("Lon")
        self.assertEqual(controller.state.suggestions, (ONTARIO,))
        await controller.suggest("L")
        self.assertEqual(controller.state.suggestions, ())
        self.assertEqual(queries, ["Lon"])

    async def test_no_search_function_means_no_suggestions(self):
        controller, states = self.make()
        await controller.suggest("London")
        self.assertEqual(states, [])

    async def test_suggestion_errors_are_silent(self):
        def boom(q):
            raise WeatherError("offline", ErrorKind.NETWORK)

        controller, _ = self.make(search_places=boom)
        await controller.suggest("London")
        self.assertEqual(controller.state.suggestions, ())
        self.assertIsNone(controller.state.error)

    async def test_only_the_newest_query_is_shown(self):
        import asyncio

        release = threading.Event()

        def search(q):
            if q == "Lo":
                release.wait(timeout=5)
                return (Place("Lo-old", "", 1, 1),)
            return (ONTARIO,)

        controller, _ = self.make(search_places=search)
        slow = asyncio.create_task(controller.suggest("Lo"))
        await asyncio.sleep(0.05)
        await controller.suggest("Lon")
        release.set()
        await slow
        self.assertEqual(controller.state.suggestions, (ONTARIO,))

    async def test_searching_or_picking_hides_suggestions_even_if_late(self):
        import asyncio

        release = threading.Event()

        def search(q):
            release.wait(timeout=5)
            return (ONTARIO,)

        controller, _ = self.make(search_places=search)
        pending = asyncio.create_task(controller.suggest("Lon"))
        await asyncio.sleep(0.05)
        await controller.search("London")  # Enter pressed before suggestions arrived
        release.set()
        await pending
        self.assertEqual(controller.state.suggestions, ())

        controller2, _ = self.make(search_places=lambda q: (ONTARIO,))
        await controller2.suggest("Lon")
        await controller2.open_place(ONTARIO)
        self.assertEqual(controller2.state.suggestions, ())


class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 29, 8, 45, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


class OfflineAndAutoRefreshTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = Clock()
        self.prefs = MemoryPreferences()
        self.calls = []
        self.offline = False

    def fetch(self, target):
        self.calls.append(target)
        if self.offline:
            raise WeatherError("No internet", ErrorKind.NETWORK)
        if target == "Zzz":
            raise WeatherError("not found", ErrorKind.NOT_FOUND)
        return replace(fetch_any(target), fetched_at=self.clock())

    def make(self, fetch_air=None):
        states = []
        controller = WeatherController(
            fetch=self.fetch, on_change=states.append, prefs=self.prefs,
            fetch_air=fetch_air, clock=self.clock,
        )
        return controller, states

    async def warm_up(self, fetch_air=None):
        """A previous run that loaded Durban successfully (and saved it)."""
        first, _ = self.make(fetch_air)
        await first.restore()
        await first.load_initial()
        self.calls.clear()

    # -- saved forecast -----------------------------------------------------------
    async def test_saved_forecast_is_shown_before_any_network_request(self):
        await self.warm_up()
        self.clock.advance(hours=2)
        controller, _ = self.make()
        await controller.restore()
        state = controller.state
        self.assertEqual(self.calls, [])
        self.assertTrue(state.from_cache)
        self.assertEqual(state.forecast.place.name, "Durban")
        self.assertEqual(state.forecast.hourly[0].time, "2026-11-29T12:00")  # re-anchored to now

        await controller.load_initial()
        self.assertEqual(controller.state.status, READY)
        self.assertFalse(controller.state.from_cache)

    async def test_offline_start_keeps_the_saved_forecast_with_a_retryable_error(self):
        await self.warm_up()
        self.offline = True
        controller, _ = self.make()
        await controller.restore()
        await controller.load_initial()
        state = controller.state
        self.assertEqual(state.status, ERROR)
        self.assertEqual(state.error.kind, ErrorKind.NETWORK)
        self.assertTrue(state.error.retryable)
        self.assertIsNotNone(state.forecast)
        self.assertTrue(state.from_cache)

    async def test_failed_search_for_another_city_hides_the_saved_forecast(self):
        await self.warm_up()
        controller, _ = self.make()
        await controller.restore()
        await controller.search("Zzz")
        self.assertIsNone(controller.state.forecast)
        self.assertFalse(controller.state.from_cache)

    async def test_saved_forecast_for_another_place_is_not_shown(self):
        await self.warm_up()
        await self.prefs.set("city", "Tokyo")
        await self.prefs.set("place", json.dumps([]))
        controller, _ = self.make()
        await controller.restore()
        self.assertIsNone(controller.state.forecast)

    async def test_too_old_saved_forecast_is_not_shown(self):
        await self.warm_up()
        self.clock.advance(hours=25)
        controller, _ = self.make()
        await controller.restore()
        self.assertIsNone(controller.state.forecast)

    async def test_air_quality_is_saved_with_the_forecast(self):
        air = AirQuality(us_aqi=42)
        await self.warm_up(fetch_air=lambda place: air)
        controller, _ = self.make()
        await controller.restore()
        self.assertEqual(controller.state.forecast.air_quality, air)

    # -- auto refresh -------------------------------------------------------------
    async def test_auto_refresh_waits_for_stale_data(self):
        controller, _ = self.make()
        self.assertFalse(await controller.auto_refresh())  # nothing loaded yet
        await controller.search("Durban")
        self.calls.clear()
        self.clock.advance(minutes=14)
        self.assertFalse(await controller.auto_refresh())
        self.clock.advance(minutes=1)
        self.assertTrue(await controller.auto_refresh())
        self.assertEqual(self.calls, ["Durban"])
        self.assertFalse(await controller.auto_refresh())  # fresh again

    async def test_auto_refresh_reloads_an_old_saved_forecast(self):
        await self.warm_up()
        self.clock.advance(minutes=20)
        controller, _ = self.make()
        await controller.restore()
        self.assertTrue(await controller.auto_refresh())
        self.assertFalse(controller.state.from_cache)

    async def test_auto_refresh_never_runs_during_a_load(self):
        import asyncio

        release = threading.Event()

        def slow(target):
            release.wait(timeout=5)
            return replace(fetch_any(target), fetched_at=self.clock())

        controller = WeatherController(fetch=slow, prefs=self.prefs, clock=self.clock)
        task = asyncio.create_task(controller.search("Durban"))
        await asyncio.sleep(0.05)
        self.clock.advance(hours=1)
        self.assertFalse(await controller.auto_refresh())
        release.set()
        await task

    async def test_network_errors_are_retried_quietly_every_few_minutes(self):
        controller, _ = self.make()
        await controller.search("Durban")
        self.offline = True
        self.clock.advance(minutes=15)
        await controller.auto_refresh()  # refresh fails -> error showing
        self.assertEqual(controller.state.status, ERROR)
        self.calls.clear()
        self.clock.advance(minutes=4)
        self.assertFalse(await controller.auto_refresh())
        self.offline = False
        self.clock.advance(minutes=1)
        self.assertTrue(await controller.auto_refresh())
        self.assertEqual(self.calls, ["Durban"])
        self.assertEqual(controller.state.status, READY)

    async def test_errors_a_retry_cannot_fix_are_never_auto_retried(self):
        controller, _ = self.make()
        await controller.search("Zzz")  # not found
        await controller.search("   ")  # empty input
        self.clock.advance(hours=2)
        for _ in range(2):
            self.assertFalse(await controller.auto_refresh())
        self.assertEqual(self.calls, ["Zzz"])


if __name__ == "__main__":
    unittest.main()


class UnitSettingsControllerTests(unittest.IsolatedAsyncioTestCase):
    def make(self, prefs=None):
        self.calls = []
        states = []

        def fetch(city):
            self.calls.append(city)
            return make_forecast(city)

        controller = WeatherController(
            fetch=fetch, on_change=states.append, prefs=prefs or MemoryPreferences()
        )
        return controller, states

    async def test_changing_units_never_refetches(self):
        controller, states = self.make()
        await controller.search("Durban")
        forecast = controller.state.forecast
        await controller.change_unit("wind_speed", "ms")
        await controller.set_units(IMPERIAL_UNITS)
        await controller.change_unit("temperature", "celsius")
        self.assertEqual(self.calls, ["Durban"])
        self.assertIs(controller.state.forecast, forecast)  # same data object, re-formatted only

    async def test_each_change_is_published_immediately(self):
        controller, states = self.make()
        await controller.change_unit("pressure", "inhg")
        self.assertEqual(states[-1].units.pressure, PressureUnit.INHG)

    async def test_setting_the_same_units_is_a_no_op(self):
        controller, states = self.make()
        await controller.set_units(METRIC_UNITS)
        self.assertEqual(states, [])

    async def test_settings_survive_a_restart(self):
        prefs = MemoryPreferences()
        first, _ = self.make(prefs)
        await first.change_unit("wind_speed", "ms")
        await first.change_unit("precipitation", "inch")
        saved = json.loads(await prefs.get("unit_settings"))
        self.assertEqual(saved["wind_speed"], "ms")

        second, _ = self.make(prefs)
        await second.restore()
        self.assertEqual(second.state.units, UnitSettings(wind_speed="ms", precipitation="inch"))

    async def test_older_metric_imperial_saves_are_migrated(self):
        cases = (("imperial", IMPERIAL_UNITS), ("metric", METRIC_UNITS), (None, METRIC_UNITS))
        for legacy, expected in cases:
            with self.subTest(legacy=legacy):
                controller, _ = self.make(MemoryPreferences({} if legacy is None else {"units": legacy}))
                await controller.restore()
                self.assertEqual(controller.state.units, expected)

    async def test_new_settings_win_over_the_old_switch(self):
        prefs = MemoryPreferences({"units": "imperial", "unit_settings": json.dumps({"wind_speed": "ms"})})
        controller, _ = self.make(prefs)
        await controller.restore()
        self.assertEqual(controller.state.units, UnitSettings(wind_speed="ms"))

    async def test_unreadable_saved_settings_fall_back_safely(self):
        cases = [("not json", METRIC_UNITS), (json.dumps([1, 2]), METRIC_UNITS),
                 (json.dumps({"temperature": "kelvin", "pressure": "inhg"}), UnitSettings(pressure="inhg")),
                 ({"wind_speed": "mph"}, UnitSettings(wind_speed="mph"))]  # a backend returning a dict
        for saved, expected in cases:
            with self.subTest(saved=saved):
                controller, _ = self.make(MemoryPreferences({"unit_settings": saved}))
                await controller.restore()
                self.assertEqual(controller.state.units, expected)

    async def test_invalid_changes_raise_and_change_nothing(self):
        controller, states = self.make()
        with self.assertRaises(ValueError):
            await controller.change_unit("wind_speed", "knots")
        with self.assertRaises(ValueError):
            await controller.change_unit("humidity", "percent")
        with self.assertRaises(TypeError):
            await controller.set_units("imperial")
        self.assertEqual(controller.state.units, METRIC_UNITS)
        self.assertEqual(states, [])
