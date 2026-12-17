"""Air quality end to end: parsing, the US AQI categories and scale, units and
formatting, missing data, API errors, caching, the saved forecast, and the
dashboard section (including following the city search)."""

import json
import math
import unittest
from dataclasses import replace
from datetime import datetime, timezone

import requests

from fixtures import PLACE, FakeResponse, fake_http, make_air_payload, make_payload, place_for
from weather_dashboard import theme
from weather_dashboard.errors import ErrorKind, WeatherError
from weather_dashboard.models import AirQuality, LoadStatus, Place, PollenReading
from weather_dashboard.presentation import air_quality as aq
from weather_dashboard.services import forecast_cache
from weather_dashboard.services.air_quality_service import AIR_VARS, AirQualityService
from weather_dashboard.services.http_client import HttpClient
from weather_dashboard.services.parsers import parse_air_quality, parse_weather_data
from weather_dashboard.utils.formatter import DASH

FULL = parse_air_quality(make_air_payload())


def payload_with(**current):
    data = make_air_payload()
    data["current"].update(current)
    return data


# ---- Parsing -----------------------------------------------------------------------------------
class ParsingTests(unittest.TestCase):
    def test_full_response(self):
        self.assertEqual(FULL.us_aqi, 42)
        self.assertEqual((FULL.pm2_5, FULL.pm10, FULL.ozone), (8.4, 15.0, 61.0))
        self.assertEqual((FULL.nitrogen_dioxide, FULL.carbon_monoxide, FULL.sulphur_dioxide),
                         (12.3, 182.0, 4.1))
        self.assertEqual((FULL.us_aqi_pm2_5, FULL.us_aqi_pm10, FULL.us_aqi_ozone), (35, 14, 42))
        self.assertEqual((FULL.us_aqi_nitrogen_dioxide, FULL.us_aqi_carbon_monoxide,
                          FULL.us_aqi_sulphur_dioxide), (11, 2, 3))
        self.assertEqual(FULL.time, "2026-11-29T10:45")
        self.assertEqual(FULL.pollen, ())  # all null outside Europe

    def test_outlook_is_the_next_24_hours_from_the_current_hour(self):
        self.assertEqual(len(FULL.outlook), 24)
        self.assertEqual(FULL.outlook[0], ("2026-11-29T10:00", 50))  # 30 + 10 * 2
        self.assertEqual(FULL.outlook[-1][0], "2026-11-30T09:00")

    def test_outlook_is_shorter_near_the_end_of_the_data_and_absent_without_hours(self):
        data = make_air_payload()
        data["current"]["time"] = "2026-11-30T20:00"
        self.assertEqual(len(parse_air_quality(data).outlook), 4)
        for hourly in (None, {}, {"time": "x"}, {"time": []}):
            with self.subTest(hourly=hourly):
                data = make_air_payload()
                data["hourly"] = hourly
                self.assertEqual(parse_air_quality(data).outlook, ())

    def test_outlook_hours_with_a_bad_value_are_kept_as_missing(self):
        data = make_air_payload()
        data["hourly"]["us_aqi"][11] = None
        self.assertEqual(parse_air_quality(data).outlook[1], ("2026-11-29T11:00", None))

    def test_pollen_keeps_only_reported_kinds(self):
        air = parse_air_quality(payload_with(grass_pollen=12.4, birch_pollen=0.0, olive_pollen=None))
        self.assertEqual(air.pollen, (PollenReading("grass", 12.4), PollenReading("birch", 0.0)))

    def test_invalid_values_become_missing(self):
        for bad in (None, "high", True, -3, math.nan, math.inf, [1], {}):
            with self.subTest(bad=bad):
                air = parse_air_quality(payload_with(us_aqi=bad, pm2_5=bad, us_aqi_ozone=bad))
                self.assertIsNone(air.us_aqi)
                self.assertIsNone(air.pm2_5)
                self.assertIsNone(air.us_aqi_ozone)
                self.assertEqual(air.pm10, 15.0)  # the rest is untouched

    def test_missing_fields_are_optional(self):
        air = parse_air_quality({"current": {"pm10": 3}})
        self.assertEqual(air.pm10, 3)
        self.assertIsNone(air.us_aqi)
        self.assertIsNone(air.nitrogen_dioxide)
        self.assertIsNone(air.time)
        self.assertEqual((air.pollen, air.outlook), ((), ()))

    def test_a_response_without_a_current_block_is_rejected(self):
        for data in ({}, {"current": None}, {"current": [1, 2]}):
            with self.subTest(data=data), self.assertRaises((KeyError, TypeError)):
                parse_air_quality(data)


# ---- AQI categories (US EPA) ---------------------------------------------------------------------
class CategoryTests(unittest.TestCase):
    def test_epa_ranges_and_boundaries(self):
        cases = {
            0: "Good", 50: "Good", 50.4: "Good", 50.5: "Moderate", 51: "Moderate", 100: "Moderate",
            101: "Unhealthy for sensitive groups", 150: "Unhealthy for sensitive groups",
            151: "Unhealthy", 200: "Unhealthy", 201: "Very unhealthy", 300: "Very unhealthy",
            301: "Hazardous", 500: "Hazardous", 650: "Hazardous",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(aq.category(value), expected)

    def test_missing_index_has_no_category(self):
        self.assertEqual(aq.category(None), DASH)

    def test_categories_are_contiguous_and_end_at_500(self):
        self.assertEqual([c[0] for c in aq.CATEGORIES],
                         ["Good", "Moderate", "Unhealthy for sensitive groups", "Unhealthy",
                          "Very unhealthy", "Hazardous"])
        self.assertEqual(aq.CATEGORIES[0][1], 0)
        self.assertEqual(aq.CATEGORIES[-1][2], 500)
        for (_, _, high), (_, low, _) in zip(aq.CATEGORIES, aq.CATEGORIES[1:], strict=False):
            self.assertEqual(low, high + 1)

    def test_every_category_has_guidance_and_a_chip_colour(self):
        for name, _, _ in aq.CATEGORIES:
            with self.subTest(name=name):
                summary, advice = aq.GUIDANCE[name]
                self.assertTrue(summary and advice)
                self.assertIn(name, theme.LEVEL_COLORS)

    def test_guidance_makes_no_medical_claims(self):
        text = " ".join(" ".join(pair) for pair in aq.GUIDANCE.values()).lower()
        for claim in ("cure", "diagnos", "treat", "prevent", "will cause", "safe for everyone", "guarantee"):
            self.assertNotIn(claim, text)
        self.assertIn("not medical advice", aq.DISCLAIMER)

    def test_scale_position(self):
        cases = {0: 0.0, 25: 0.0833, 50: 0.1667, 100: 0.3333, 150: 0.5, 200: 0.6667, 300: 0.8333,
                 500: 1.0, 900: 1.0, -5: 0.0}
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertAlmostEqual(aq.scale_position(value), expected, places=4)
        self.assertIsNone(aq.scale_position(None))
        positions = [aq.scale_position(v) for v in range(0, 501, 5)]
        self.assertEqual(positions, sorted(positions))  # never goes backwards

    def test_scale_position_lands_in_its_category_segment(self):
        for i, (name, low, high) in enumerate(aq.CATEGORIES):
            for value in (low, high):
                position = aq.scale_position(value)
                self.assertLessEqual(i / 6 - 1e-4, position, name)  # rounded to 4 places
                self.assertLessEqual(position, (i + 1) / 6 + 1e-4, name)


# ---- Units and formatting -----------------------------------------------------------------------
class UnitTests(unittest.TestCase):
    def test_concentrations(self):
        cases = {8.4: "8.4", 0: "0", 15.0: "15", 99.94: "99.9", 100: "100", 182.0: "182",
                 1250.4: "1,250", None: DASH}
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(aq.concentration(value), expected)

    def test_units_are_explained_and_attached_to_every_pollutant(self):
        view = aq.build_air_quality_view(FULL)
        for p in view.pollutants:
            with self.subTest(p=p.key):
                self.assertEqual(p.unit, "µg/m³")
                self.assertIn("µg/m³", p.about)
                self.assertIn("micrograms per cubic metre", p.about)
        self.assertIn("µg/m³", view.unit_note)
        self.assertIn("grains per cubic metre", view.unit_note)

    def test_pollen_is_counted_in_grains(self):
        air = replace(FULL, pollen=(PollenReading("grass", 12.4), PollenReading("ragweed", 1400.0)))
        view = aq.build_air_quality_view(air)
        self.assertEqual([(p.name, p.value) for p in view.pollen],
                         [("Grass", "12 grains/m³"), ("Ragweed", "1,400 grains/m³")])
        self.assertEqual(view.pollen_note, "")

    def test_averaging_periods_are_given(self):
        about = {p.key: p.about for p in aq.build_air_quality_view(FULL).pollutants}
        self.assertIn("24-hour average", about["pm2_5"])
        self.assertIn("8-hour average", about["carbon_monoxide"])
        self.assertIn("1-hour and 8-hour", about["ozone"])


# ---- The view --------------------------------------------------------------------------------------
class ViewTests(unittest.TestCase):
    def test_full_view(self):
        view = aq.build_air_quality_view(FULL)
        self.assertTrue(view.available)
        self.assertEqual((view.aqi, view.category), ("42", "Good"))
        self.assertEqual(view.summary, aq.GUIDANCE["Good"][0])
        self.assertEqual(view.main_pollutant, "Ozone (O3)")  # sub-index 42, the highest
        self.assertEqual(view.updated, "Reading for 10:45, local time")
        self.assertEqual(view.outlook, "Highest in the next 24 hours: 76 (Moderate) at 23:00")
        self.assertEqual([p.label for p in view.pollutants], ["PM2.5", "PM10", "O3", "NO2", "CO", "SO2"])
        pm = view.pollutants[0]
        self.assertEqual((pm.value, pm.index, pm.category), ("8.4", "35", "Good"))
        self.assertEqual(view.missing_note, "")
        self.assertEqual(view.pollen, ())
        self.assertIn("Europe", view.pollen_note)

    def test_one_standard_clearly_named(self):
        view = aq.build_air_quality_view(FULL)
        self.assertEqual(view.standard, "US AQI")
        self.assertIn("US EPA", view.standard_note)
        self.assertIn("0–500", view.standard_note)
        everything = json.dumps([view.standard_note, view.summary, view.advice, view.disclaimer,
                                 *[p.about for p in view.pollutants]], ensure_ascii=False).lower()
        self.assertNotIn("european", everything)  # no second scale to confuse
        self.assertNotIn("european_aqi", AIR_VARS)

    def test_main_pollutant_ties_and_absence(self):
        tie = replace(FULL, us_aqi_pm2_5=42, us_aqi_ozone=42)
        self.assertEqual(aq.main_pollutant(tie).key, "pm2_5")  # earlier in the list wins
        none = replace(FULL, **{f"us_aqi_{p.key}": None for p in aq.POLLUTANTS})
        self.assertIsNone(aq.main_pollutant(none))
        self.assertEqual(aq.build_air_quality_view(none).main_pollutant, "")

    def test_outlook_ignores_missing_hours_and_can_be_absent(self):
        air = replace(FULL, outlook=(("2026-11-29T10:00", None), ("2026-11-29T11:00", 120.0)))
        self.assertEqual(aq.outlook(air),
                         "Highest in the next 2 hours: 120 (Unhealthy for sensitive groups) at 11:00")
        self.assertEqual(aq.outlook(replace(FULL, outlook=(("2026-11-29T10:00", None),))), "")
        self.assertEqual(aq.outlook(replace(FULL, outlook=())), "")

    def test_higher_categories_get_their_guidance(self):
        for value, name in ((75, "Moderate"), (130, "Unhealthy for sensitive groups"), (180, "Unhealthy"),
                            (250, "Very unhealthy"), (420, "Hazardous")):
            with self.subTest(name=name):
                view = aq.build_air_quality_view(replace(FULL, us_aqi=value))
                self.assertEqual(view.category, name)
                self.assertEqual((view.summary, view.advice), aq.GUIDANCE[name])
                self.assertEqual(view.disclaimer, aq.DISCLAIMER)

    def test_missing_pollutants_are_named(self):
        air = replace(FULL, nitrogen_dioxide=None, us_aqi_nitrogen_dioxide=None,
                      carbon_monoxide=None, us_aqi_carbon_monoxide=None)
        view = aq.build_air_quality_view(air)
        self.assertTrue(view.available)
        self.assertEqual(view.missing_note, "Not available here: NO2, CO.")
        no2 = next(p for p in view.pollutants if p.key == "nitrogen_dioxide")
        self.assertEqual((no2.value, no2.index, no2.category, no2.available), (DASH, DASH, DASH, False))

    def test_concentrations_without_an_overall_index(self):
        view = aq.build_air_quality_view(AirQuality(pm10=3))
        self.assertTrue(view.available)
        self.assertEqual((view.aqi, view.category, view.scale_position), (DASH, DASH, None))
        self.assertEqual(view.main_pollutant, "")
        self.assertIn("isn't available", view.summary)

    def test_no_reading_at_all(self):
        for air in (None, AirQuality()):
            with self.subTest(air=air):
                view = aq.build_air_quality_view(air)
                self.assertFalse(view.available)
                self.assertEqual(view.aqi, DASH)
                self.assertTrue(view.missing_note)
                self.assertEqual(view.standard, "US AQI")


# ---- Service: API errors and caching -----------------------------------------------------------------
class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def service(responses, **kwargs):
    calls = []

    def get(url, params=None, timeout=None, headers=None):
        calls.append(params)
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    client = HttpClient(get, retry_delay=0, sleep=lambda seconds: None)
    return AirQualityService(client, **kwargs), calls


OTHER = Place("Tokyo", "Japan", 35.69, 139.69)


class ServiceTests(unittest.TestCase):
    def test_uses_the_places_coordinates(self):
        svc, calls = service([FakeResponse(make_air_payload())])
        svc.fetch(OTHER)
        self.assertEqual((calls[0]["latitude"], calls[0]["longitude"]), (35.69, 139.69))
        self.assertEqual(calls[0]["timezone"], "auto")

    def test_api_errors(self):
        cases = [
            (requests.exceptions.ConnectionError(), ErrorKind.NETWORK),
            (requests.exceptions.Timeout(), ErrorKind.TIMEOUT),
            (FakeResponse({"error": True, "reason": "bad"}, 400), ErrorKind.HTTP),
            (FakeResponse({}, 503), ErrorKind.HTTP),
            (FakeResponse({"current": "nope"}), ErrorKind.DATA),
        ]
        for response, kind in cases:
            with self.subTest(kind=kind):
                with fake_http(side_effect=[response] * 3) as (_, svc):
                    with self.assertRaises(WeatherError) as ctx:
                        svc.air.fetch(PLACE)
                self.assertEqual(ctx.exception.kind, kind)

    def test_a_second_fetch_for_the_same_place_is_served_from_the_cache(self):
        svc, calls = service([FakeResponse(make_air_payload())])
        first = svc.fetch(PLACE)
        self.assertIs(svc.fetch(PLACE), first)
        self.assertEqual((len(calls), svc.requests), (1, 1))

    def test_places_are_cached_separately(self):
        svc, calls = service([FakeResponse(make_air_payload()), FakeResponse(payload_with(us_aqi=90))])
        self.assertEqual(svc.fetch(PLACE).us_aqi, 42)
        self.assertEqual(svc.fetch(OTHER).us_aqi, 90)
        self.assertEqual(svc.fetch(PLACE).us_aqi, 42)
        self.assertEqual(len(calls), 2)

    def test_entries_expire(self):
        clock = Clock()
        svc, calls = service([FakeResponse(make_air_payload()), FakeResponse(payload_with(us_aqi=60))],
                             ttl=60, clock=clock)
        svc.fetch(PLACE)
        clock.now += 59
        self.assertEqual(svc.fetch(PLACE).us_aqi, 42)
        clock.now += 1
        self.assertEqual(svc.fetch(PLACE).us_aqi, 60)
        self.assertEqual(len(calls), 2)

    def test_force_skips_the_cache(self):
        svc, calls = service([FakeResponse(make_air_payload()), FakeResponse(payload_with(us_aqi=61))])
        svc.fetch(PLACE)
        self.assertEqual(svc.fetch(PLACE, force=True).us_aqi, 61)
        self.assertEqual(svc.cached(PLACE).us_aqi, 61)

    def test_failures_are_not_cached(self):
        svc, calls = service([FakeResponse({}, 500), FakeResponse({}, 500), FakeResponse({}, 500),
                              FakeResponse(make_air_payload())])
        with self.assertRaises(WeatherError):
            svc.fetch(PLACE)
        self.assertIsNone(svc.cached(PLACE))
        self.assertEqual(svc.fetch(PLACE).us_aqi, 42)

    def test_cache_is_bounded(self):
        svc, _ = service([FakeResponse(make_air_payload()) for _ in range(4)], max_entries=2)
        places = [place_for(n) for n in ("A", "B", "C")]
        for p in places:
            svc.fetch(p)
        self.assertIsNone(svc.cached(places[0]))  # least recently used is dropped
        self.assertIsNotNone(svc.cached(places[2]))
        svc.clear()
        self.assertIsNone(svc.cached(places[2]))


# ---- Saved forecast (offline start) -------------------------------------------------------------------
class SavedForecastTests(unittest.TestCase):
    FETCHED = datetime(2026, 11, 29, 8, 45, tzinfo=timezone.utc)

    def round_trip(self, air):
        fc = parse_weather_data(PLACE, make_payload(), fetched_at=self.FETCHED)
        return forecast_cache.decode(forecast_cache.encode(replace(fc, air_quality=air)), self.FETCHED)

    def test_every_field_survives(self):
        air = replace(FULL, pollen=(PollenReading("grass", 12.4),))
        self.assertEqual(self.round_trip(air).air_quality, air)

    def test_bad_saved_parts_are_dropped(self):
        fc = parse_weather_data(PLACE, make_payload(), fetched_at=self.FETCHED)
        record = json.loads(forecast_cache.encode(replace(fc, air_quality=FULL)))
        record["air"]["ozone"] = "lots"
        record["air"]["pollen"] = [["grass", "x"], "junk", ["birch", 3]]
        record["air"]["outlook"] = [["2026-11-29T10:00", 50], ["bad"], 7]
        decoded = forecast_cache.decode(json.dumps(record), self.FETCHED).air_quality
        self.assertIsNone(decoded.ozone)
        self.assertEqual(decoded.us_aqi, 42)
        self.assertEqual(decoded.pollen, (PollenReading("birch", 3),))
        self.assertEqual(decoded.outlook, (("2026-11-29T10:00", 50),))


# ---- Dashboard section ----------------------------------------------------------------------------------
class PanelTests(unittest.TestCase):
    def setUp(self):
        from weather_dashboard.components.air_quality_panel import AirQualityPanel

        self.panel = AirQualityPanel()

    def show(self, air, status=LoadStatus.READY):
        self.panel.update(aq.build_air_quality_view(air) if air else None, status)

    def test_reading(self):
        self.show(FULL)
        p = self.panel
        self.assertTrue(p.control.visible and p.body.visible)
        self.assertFalse(p.state.visible)
        self.assertEqual(p.aqi.value, "42")
        self.assertEqual(p.level.text.value, "Good")
        self.assertEqual(p.level.control.bgcolor, theme.LEVEL_COLORS["Good"][0])
        self.assertEqual(p.aqi.semantics_label, "US AQI 42, Good")
        self.assertIn("US AQI", p.standard.content.value)
        self.assertIn("US EPA", p.standard.tooltip)
        self.assertEqual(p.main.value, "Main pollutant: Ozone (O3)")
        self.assertTrue(p.marker_box.visible)
        self.assertEqual(set(p.tiles), {"pm2_5", "pm10", "ozone", "nitrogen_dioxide",
                                        "carbon_monoxide", "sulphur_dioxide"})
        self.assertIn("µg/m³", p.tiles["pm2_5"].tooltip)
        self.assertFalse(p.pollen.visible)
        self.assertTrue(p.pollen_note.visible)
        self.assertFalse(p.missing.visible)
        self.assertTrue(p.about.controls)

    def test_tiles_wrap_into_rows(self):
        self.show(FULL)
        self.assertEqual(len(self.panel.grid.controls), 2)  # 6 tiles, 3 per row
        self.panel.set_columns(2)
        self.assertEqual(len(self.panel.grid.controls), 3)

    def test_states(self):
        self.show(None, LoadStatus.IDLE)
        self.assertFalse(self.panel.control.visible)  # feature off: no empty card
        self.show(None, LoadStatus.LOADING)
        self.assertTrue(self.panel.control.visible and self.panel.state.visible)
        self.assertFalse(self.panel.body.visible)
        self.assertEqual(self.panel.state_text.value, "Loading air quality…")
        self.show(None, LoadStatus.ERROR)
        self.assertFalse(self.panel.state_ring.visible)
        self.assertIn("isn't available", self.panel.state_text.value)
        self.show(AirQuality(), LoadStatus.READY)  # a response with nothing in it
        self.assertTrue(self.panel.state.visible)
        self.assertFalse(self.panel.body.visible)

    def test_pollen_and_missing_values(self):
        self.show(replace(FULL, pollen=(PollenReading("grass", 12.4),), nitrogen_dioxide=None,
                          us_aqi_nitrogen_dioxide=None))
        self.assertTrue(self.panel.pollen.visible)
        self.assertEqual(self.panel.pollen.controls[0].content.value, "Grass · 12 grains/m³")
        self.assertFalse(self.panel.pollen_note.visible)
        self.assertEqual(self.panel.missing.value, "Not available here: NO2.")
        self.assertEqual(self.panel.tiles["nitrogen_dioxide"].opacity, 0.7)


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    def make(self, fetch_air):
        from test_dashboard import make_app

        return make_app(fetch_air=fetch_air)

    async def test_section_follows_the_city_search(self):
        seen = []

        def fetch_air(place):
            seen.append(place)
            return replace(FULL, us_aqi=42 if place.name == "Durban" else 160)

        app = self.make(fetch_air)
        await app.start()
        self.assertTrue(app.air.control.visible)
        self.assertEqual(app.air.aqi.value, "42")
        self.assertIn(app.air.control, app.main.controls)
        self.assertIn(app.air.control, app.cards)

        app.search_bar.value = "Tokyo"
        await app.on_search(None)
        self.assertEqual(app.air.aqi.value, "160")
        self.assertEqual(app.air.level.text.value, "Unhealthy")
        self.assertEqual(seen[-1], place_for("Tokyo"))  # the searched city's coordinates
        self.assertEqual(app.stats.values["aqi"].value, "160")  # the compact tile agrees

    async def test_failure_leaves_the_forecast_alone(self):
        def fetch_air(place):
            raise WeatherError("down", ErrorKind.HTTP)

        app = self.make(fetch_air)
        await app.start()
        self.assertTrue(app.current_weather.control.visible)
        self.assertFalse(app.banner.control.visible)
        self.assertTrue(app.air.control.visible and app.air.state.visible)
        self.assertIn("isn't available", app.air.state_text.value)

    async def test_hidden_without_the_feature(self):
        app = self.make(None)
        await app.start()
        self.assertFalse(app.air.control.visible)


if __name__ == "__main__":
    unittest.main()
