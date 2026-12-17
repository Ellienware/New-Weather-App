import unittest
from datetime import datetime, timezone
from unittest import mock

import requests

from fixtures import PLACE, PLACE_JSON, FakeResponse, fake_http, make_air_payload, make_hourly, make_payload
from weather_dashboard.config import AIR_QUALITY_URL, FORECAST_URL, SUGGESTION_COUNT
from weather_dashboard.errors import EMPTY_CITY_MESSAGE, ErrorKind, WeatherError
from weather_dashboard.models import Place
from weather_dashboard.services.geocoding_service import GeocodingService, validate_city
from weather_dashboard.services.http_client import HttpClient, http_error_message
from weather_dashboard.services.parsers import parse_daily, parse_hourly, parse_weather_data
from weather_dashboard.services.weather_service import CURRENT_VARS, DAILY_VARS, HOURLY_VARS


class ParseTests(unittest.TestCase):
    def test_hourly_starts_at_current_hour(self):
        hours = parse_hourly(make_hourly(), "2026-11-29T10:45")
        self.assertEqual(hours[0].time, "2026-11-29T10:00")
        self.assertEqual(hours[0].temperature, 20.0)
        self.assertEqual(len(hours), 24)

    def test_hourly_crosses_midnight_and_runs_out(self):
        hours = parse_hourly(make_hourly(), "2026-11-29T22:10", count=4)
        self.assertEqual([h.time[-5:] for h in hours], ["22:00", "23:00", "00:00", "01:00"])
        self.assertEqual(len(parse_hourly(make_hourly(hours=12), "2026-11-29T10:00")), 2)

    def test_hourly_entirely_in_the_past_is_dropped_not_shown_as_now(self):
        # Data ends on the 29th but it is already the 30th at the place.
        self.assertEqual(parse_hourly(make_hourly(24), "2026-11-30T10:45"), ())

    def test_hourly_chart_fields_are_read_per_hour(self):
        hours = parse_hourly(make_hourly(), "2026-11-29T10:45", count=3)
        # make_hourly: feels-like = 11.5 + h, wind = 5 + (h % 12) * 1.5, gusts = 9 + (h % 12) * 2.5
        self.assertEqual([h.feels_like for h in hours], [21.5, 22.5, 23.5])
        self.assertEqual([h.wind_speed for h in hours], [20.0, 21.5, 5.0])
        self.assertEqual([h.wind_gusts for h in hours], [34.0, 36.5, 9.0])

    def test_hourly_chart_fields_are_requested(self):
        for name in ("apparent_temperature", "wind_speed_10m", "wind_gusts_10m", "temperature_2m",
                     "precipitation_probability"):
            self.assertIn(name, HOURLY_VARS.split(","))

    def test_hourly_is_day_flag(self):
        hours = parse_hourly(make_hourly(), "2026-11-29T03:00", count=4)
        self.assertEqual([h.is_day for h in hours], [False, False, True, True])

    def test_forecast_values(self):
        fc = parse_weather_data(PLACE, make_payload())
        self.assertEqual(fc.place.label, "Durban, South Africa")
        self.assertEqual(fc.current.temperature, 22.4)
        self.assertEqual(fc.current.feels_like, 24.1)
        self.assertEqual(fc.current.weather_code, 2)
        self.assertEqual(fc.utc_offset_seconds, 7200)
        self.assertEqual(len(fc.hourly), 24)
        self.assertEqual(len(fc.daily), 5)
        self.assertEqual(fc.daily[0].sunrise, "2026-11-29T04:55")
        self.assertIsNone(parse_daily(make_payload()["daily"], days=6)[5].rain_probability)

    def test_place_without_country(self):
        place = Place("Nowhere", "", 0, 0)
        self.assertEqual(place.label, "Nowhere")


class TolerantParsingTests(unittest.TestCase):
    def test_missing_rain_probability_does_not_break_the_screen(self):
        payload = make_payload()
        del payload["hourly"]["precipitation_probability"]
        fc = parse_weather_data(PLACE, payload)
        self.assertEqual(len(fc.hourly), 24)
        self.assertIsNone(fc.hourly[0].rain_probability)

    def test_forecasts_saved_before_the_charts_have_no_hourly_wind_or_feels_like(self):
        payload = make_payload()
        for key in ("apparent_temperature", "wind_speed_10m", "wind_gusts_10m"):
            del payload["hourly"][key]
        fc = parse_weather_data(PLACE, payload)
        self.assertEqual(len(fc.hourly), 24)
        seen = {(h.feels_like, h.wind_speed, h.wind_gusts) for h in fc.hourly}
        self.assertEqual(seen, {(None, None, None)})
        self.assertEqual(fc.hourly[0].temperature, 20.0)

    def test_null_hours_stay_null(self):
        payload = make_payload()
        payload["hourly"]["wind_speed_10m"][11] = None
        fc = parse_weather_data(PLACE, payload)
        self.assertIsNone(fc.hourly[1].wind_speed)  # hour 11: no value is made up

    def test_null_sunrise_and_sunset(self):
        payload = make_payload()
        payload["daily"]["sunrise"][0] = None
        payload["daily"]["sunset"][0] = None
        fc = parse_weather_data(PLACE, payload)
        self.assertIsNone(fc.daily[0].sunrise)
        self.assertEqual(fc.current.temperature, 22.4)

    def test_missing_hourly_or_daily_blocks_give_empty_lists(self):
        payload = make_payload()
        del payload["hourly"], payload["daily"]
        fc = parse_weather_data(PLACE, payload)
        self.assertEqual((fc.hourly, fc.daily), ((), ()))

    def test_current_block_is_required(self):
        payload = make_payload()
        del payload["current"]
        with self.assertRaises(KeyError):
            parse_weather_data(PLACE, payload)


class FetchTests(unittest.TestCase):
    @staticmethod
    def geo():
        return FakeResponse({"results": [PLACE_JSON]})

    def fail_kind(self, **patch_kwargs):
        with fake_http(**patch_kwargs) as (_, svc):
            with self.assertRaises(WeatherError) as ctx:
                svc.weather.fetch("Durban")
        return ctx.exception

    def test_success_and_request_parameters(self):
        with fake_http(side_effect=[self.geo(), FakeResponse(make_payload())]) as (get, svc):
            fc = svc.weather.fetch("Durban")
        self.assertEqual(fc.place.label, "Durban, South Africa")
        params = get.call_args_list[1].kwargs["params"]
        self.assertEqual(params["timezone"], "auto")
        self.assertEqual(params["forecast_days"], 5)
        self.assertEqual(params["temperature_unit"], "celsius")
        self.assertIn("is_day", params["current"])

    def test_coordinates_are_cached_so_refresh_skips_geocoding(self):
        responses = [self.geo(), FakeResponse(make_payload()), FakeResponse(make_payload())]
        with fake_http(side_effect=responses) as (get, svc):
            svc.weather.fetch("Durban")
            svc.weather.fetch("  durban ")
        self.assertEqual(get.call_count, 3)  # 1 geocode + 2 forecasts

    def test_city_not_found(self):
        with fake_http(return_value=FakeResponse({})) as (_, svc):
            with self.assertRaises(WeatherError) as ctx:
                svc.weather.fetch("Zzzzz")
        self.assertEqual(ctx.exception.kind, ErrorKind.NOT_FOUND)
        self.assertIn("Zzzzz", str(ctx.exception))
        self.assertFalse(ctx.exception.retryable)

    def test_empty_city_makes_no_request(self):
        with fake_http() as (get, svc):
            with self.assertRaises(WeatherError) as ctx:
                svc.weather.fetch("   ")
        self.assertEqual(ctx.exception.kind, ErrorKind.INPUT)
        get.assert_not_called()

    def test_no_internet(self):
        err = self.fail_kind(side_effect=requests.exceptions.ConnectionError())
        self.assertEqual(err.kind, ErrorKind.NETWORK)
        self.assertIn("No internet", str(err))
        self.assertTrue(err.retryable)

    def test_timeout(self):
        err = self.fail_kind(side_effect=requests.exceptions.Timeout())
        self.assertEqual(err.kind, ErrorKind.TIMEOUT)
        self.assertIn("too long", str(err))

    def test_other_request_errors_are_friendly(self):
        err = self.fail_kind(side_effect=requests.exceptions.ChunkedEncodingError())
        self.assertEqual(err.kind, ErrorKind.NETWORK)

    def test_http_error_includes_status(self):
        err = self.fail_kind(return_value=FakeResponse({}, status=500))
        self.assertEqual(err.kind, ErrorKind.HTTP)
        self.assertIn("500", str(err))

    def test_http_error_shows_the_api_reason(self):
        body = {"error": True, "reason": "Latitude out of range"}
        err = self.fail_kind(return_value=FakeResponse(body, 400))
        self.assertIn("Latitude out of range", str(err))

    def test_rate_limit_message(self):
        err = self.fail_kind(return_value=FakeResponse({}, status=429))
        self.assertIn("Too many requests", str(err))

    def test_unexpected_data(self):
        bad = make_payload()
        del bad["current"]
        err = self.fail_kind(side_effect=[self.geo(), FakeResponse(bad)])
        self.assertEqual(err.kind, ErrorKind.DATA)
        self.assertIn("unexpected", str(err))

    def test_invalid_json_is_reported_as_unexpected_data(self):
        class BadJson(FakeResponse):
            def json(self):
                raise ValueError("not json")

        err = self.fail_kind(return_value=BadJson({}))
        self.assertEqual(err.kind, ErrorKind.DATA)

    def test_requests_json_decode_error_is_data_not_network(self):
        # requests' JSONDecodeError is also a RequestException; it must not be
        # reported as "couldn't reach the weather service".
        class RealBadJson(FakeResponse):
            def json(self):
                raise requests.exceptions.JSONDecodeError("Expecting value", "<html>", 0)

        for responses in ([RealBadJson({})], [self.geo(), RealBadJson({})]):
            with self.subTest(failing_request=len(responses)):
                err = self.fail_kind(side_effect=responses)
                self.assertEqual(err.kind, ErrorKind.DATA)
                self.assertIn("unexpected", str(err))

    def test_fetch_records_when_the_data_was_downloaded(self):
        moment = datetime(2026, 11, 29, 8, 45, tzinfo=timezone.utc)
        responses = [self.geo(), FakeResponse(make_payload())]
        with fake_http(clock=lambda: moment, side_effect=responses) as (_, svc):
            fc = svc.weather.fetch("Durban")
        self.assertEqual(fc.fetched_at, moment)

    def test_default_clock_is_utc(self):
        with fake_http(side_effect=[self.geo(), FakeResponse(make_payload())]) as (_, svc):
            fc = svc.weather.fetch("Durban")
        self.assertEqual(fc.fetched_at.utcoffset().total_seconds(), 0)


class NewFieldTests(unittest.TestCase):
    def test_new_current_and_daily_fields_are_parsed(self):
        fc = parse_weather_data(PLACE, make_payload())
        c = fc.current
        self.assertEqual(
            (c.wind_direction, c.wind_gusts, c.precipitation, c.cloud_cover,
             c.visibility, c.dew_point, c.uv_index),
            (225, 25.2, 0.4, 40, 24140.0, 16.6, 6.3),
        )
        d = fc.daily[1]
        self.assertEqual((d.precipitation_sum, d.wind_max, d.daylight_duration), (1.25, 18.0, 49560.0))

    def test_new_fields_are_optional(self):
        payload = make_payload()
        for key in ("wind_direction_10m", "visibility", "uv_index", "dew_point_2m"):
            del payload["current"][key]
        del payload["daily"]["daylight_duration"]
        fc = parse_weather_data(PLACE, payload)
        self.assertIsNone(fc.current.visibility)
        self.assertIsNone(fc.daily[0].daylight_duration)
        self.assertEqual(fc.current.temperature, 22.4)

    def test_request_asks_for_the_new_variables(self):
        for var in ("wind_direction_10m", "wind_gusts_10m", "visibility", "dew_point_2m", "uv_index"):
            self.assertIn(var, CURRENT_VARS.split(","))
        for var in ("precipitation_sum", "wind_speed_10m_max", "daylight_duration"):
            self.assertIn(var, DAILY_VARS.split(","))


class RetryTests(unittest.TestCase):
    def run_fetch(self, responses):
        with fake_http(side_effect=responses) as (get, svc):
            try:
                return svc.weather.fetch("Durban"), get.call_count
            except WeatherError as err:
                return err, get.call_count

    def test_one_dropped_connection_is_retried(self):
        geo = FakeResponse({"results": [PLACE_JSON]})
        responses = [requests.exceptions.ConnectionError(), geo, FakeResponse(make_payload())]
        result, calls = self.run_fetch(responses)
        self.assertEqual(result.place.name, "Durban")
        self.assertEqual(calls, 3)

    def test_server_error_is_retried_once_then_reported(self):
        geo = FakeResponse({"results": [PLACE_JSON]})
        ok, calls = self.run_fetch([geo, FakeResponse({}, 503), FakeResponse(make_payload())])
        self.assertEqual(ok.place.name, "Durban")
        self.assertEqual(calls, 3)
        err, calls = self.run_fetch([geo, FakeResponse({}, 503), FakeResponse({}, 503)])
        self.assertEqual((err.kind, calls), (ErrorKind.HTTP, 3))
        self.assertIn("503", str(err))

    def test_client_errors_rate_limits_and_timeouts_are_not_retried(self):
        for first in (FakeResponse({}, 400), FakeResponse({}, 429),
                      requests.exceptions.Timeout(), requests.exceptions.ConnectTimeout()):
            with self.subTest(first=first):
                _, calls = self.run_fetch([first, FakeResponse({"results": [PLACE_JSON]})])
                self.assertEqual(calls, 1)

    def test_timeout_message_survives_connect_timeout(self):
        err, _ = self.run_fetch([requests.exceptions.ConnectTimeout()])
        self.assertEqual(err.kind, ErrorKind.TIMEOUT)


class PlaceCacheTests(unittest.TestCase):
    def test_cache_is_bounded_and_drops_the_oldest(self):
        geocoder = GeocodingService(HttpClient(mock.Mock()), cache_size=2)
        for name in ("a", "b", "c"):
            geocoder._remember(name, PLACE)
        self.assertIsNone(geocoder._cached("a"))
        self.assertIs(geocoder._cached("c"), PLACE)
        geocoder._remember("c", PLACE)  # re-putting an existing key evicts nothing
        self.assertIs(geocoder._cached("b"), PLACE)

    def test_each_service_has_its_own_cache(self):
        with fake_http(side_effect=[FakeResponse({"results": [PLACE_JSON]})]) as (_, first):
            first.geocoder.geocode("Durban")
        with fake_http() as (get, second):
            self.assertIsNone(second.geocoder._cached("durban"))
            get.assert_not_called()


class AirQualityTests(unittest.TestCase):
    def test_success_and_request_parameters(self):
        with fake_http(return_value=FakeResponse(make_air_payload())) as (get, svc):
            air = svc.air.fetch(PLACE)
        self.assertEqual((air.us_aqi, air.pm2_5, air.pm10), (42, 8.4, 15.0))
        url = get.call_args.args[0]
        params = get.call_args.kwargs["params"]
        self.assertEqual(url, AIR_QUALITY_URL)
        self.assertEqual((params["latitude"], params["longitude"]), (PLACE.latitude, PLACE.longitude))
        current = params["current"].split(",")
        for name in ("us_aqi", "pm2_5", "pm10", "ozone", "nitrogen_dioxide", "carbon_monoxide",
                     "us_aqi_pm2_5", "us_aqi_ozone", "grass_pollen"):
            self.assertIn(name, current)
        self.assertEqual(params["hourly"], "us_aqi")  # the 24-hour outlook, same request

    def test_partial_values_are_optional(self):
        with fake_http(return_value=FakeResponse({"current": {"pm10": 3}})) as (_, svc):
            air = svc.air.fetch(PLACE)
        self.assertEqual((air.us_aqi, air.pm10), (None, 3))

    def test_failures_use_the_same_friendly_errors(self):
        cases = [
            (requests.exceptions.ConnectionError(), ErrorKind.NETWORK),
            (requests.exceptions.Timeout(), ErrorKind.TIMEOUT),
            (FakeResponse({}, 400), ErrorKind.HTTP),
            (FakeResponse({}), ErrorKind.DATA),  # no "current" block
        ]
        for response, kind in cases:
            with self.subTest(kind=kind):
                with fake_http(side_effect=[response, response]) as (_, svc):
                    with self.assertRaises(WeatherError) as ctx:
                        svc.air.fetch(PLACE)
                self.assertEqual(ctx.exception.kind, kind)


LONDON_UK = {"name": "London", "admin1": "England", "country": "United Kingdom",
             "latitude": 51.50853, "longitude": -0.12574}
LONDON_CA = {"name": "London", "admin1": "Ontario", "country": "Canada",
             "latitude": 42.98339, "longitude": -81.23304}


class PlaceModelTests(unittest.TestCase):
    def test_labels(self):
        uk = Place.from_dict(LONDON_UK)
        self.assertEqual(uk.label, "London, United Kingdom")  # unchanged short label
        self.assertEqual(uk.region, "England, United Kingdom")
        self.assertEqual(uk.full_label, "London, England, United Kingdom")
        # admin1 equal to the name (city-states) and missing parts are skipped
        self.assertEqual(Place("Singapore", "Singapore", 1.3, 103.8, "Singapore").full_label,
                         "Singapore, Singapore")
        self.assertEqual(Place("Nowhere", "", 0, 0).full_label, "Nowhere")

    def test_key_identifies_the_spot(self):
        a = Place("Durban", "South Africa", -29.8579, 31.0292)
        b = Place("eThekwini", "ZA", -29.8611, 31.0299, "KwaZulu-Natal")
        self.assertEqual(a.key, b.key)
        self.assertNotEqual(Place.from_dict(LONDON_UK).key, Place.from_dict(LONDON_CA).key)

    def test_dict_round_trip(self):
        place = Place.from_dict(LONDON_CA)
        self.assertEqual(Place.from_dict(place.to_dict()), place)

    def test_from_dict_rejects_bad_data(self):
        bad = [None, "London", [], {}, {"name": "", "latitude": 1, "longitude": 1},
               {"name": "X", "latitude": "1", "longitude": 1},
               {"name": "X", "latitude": True, "longitude": 1},
               {"name": "X", "latitude": 91, "longitude": 1}, {"name": "X", "latitude": 1, "longitude": 181},
               {"name": 5, "latitude": 1, "longitude": 1}]
        for value in bad:
            with self.subTest(value=value):
                self.assertIsNone(Place.from_dict(value))
        odd = Place.from_dict({"name": " X ", "latitude": 1, "longitude": 2, "country": 3})
        self.assertEqual((odd.name, odd.country, odd.admin1), ("X", "", ""))


class SearchPlacesTests(unittest.TestCase):
    def test_returns_several_matches_with_regions(self):
        found = FakeResponse({"results": [LONDON_UK, LONDON_CA]})
        with fake_http(return_value=found) as (get, svc):
            places = svc.geocoder.search("Lond")
        self.assertEqual([p.full_label for p in places],
                         ["London, England, United Kingdom", "London, Ontario, Canada"])
        self.assertEqual(get.call_args.kwargs["params"]["count"], SUGGESTION_COUNT)

    def test_too_short_makes_no_request(self):
        with fake_http() as (get, svc):
            self.assertEqual(svc.geocoder.search(" L "), ())
            self.assertEqual(svc.geocoder.search(None), ())
        get.assert_not_called()

    def test_no_match_is_empty_not_an_error(self):
        with fake_http(return_value=FakeResponse({})) as (_, svc):
            self.assertEqual(svc.geocoder.search("Zzzzz"), ())

    def test_malformed_and_duplicate_entries_are_skipped(self):
        results = [{"name": "Broken"}, LONDON_UK, dict(LONDON_UK), {"latitude": "x"}, LONDON_CA]
        with fake_http(return_value=FakeResponse({"results": results})) as (_, svc):
            places = svc.geocoder.search("London")
        self.assertEqual([p.admin1 for p in places], ["England", "Ontario"])

    def test_network_errors_are_friendly(self):
        with fake_http(side_effect=requests.exceptions.ConnectionError()) as (_, svc):
            with self.assertRaises(WeatherError) as ctx:
                svc.geocoder.search("London")
        self.assertEqual(ctx.exception.kind, ErrorKind.NETWORK)

    def test_typed_search_still_takes_the_top_match_and_keeps_its_region(self):
        responses = [FakeResponse({"results": [LONDON_UK]}), FakeResponse(make_payload())]
        with fake_http(side_effect=responses) as (get, svc):
            fc = svc.weather.fetch("London")
        self.assertEqual(get.call_args_list[0].kwargs["params"]["count"], 1)
        self.assertEqual(fc.place.label, "London, United Kingdom")
        self.assertEqual(fc.place.admin1, "England")

    def test_forecast_for_an_exact_place_skips_geocoding(self):
        place = Place.from_dict(LONDON_CA)
        with fake_http(return_value=FakeResponse(make_payload())) as (get, svc):
            fc = svc.weather.fetch(place)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[0], FORECAST_URL)
        self.assertEqual(get.call_args.kwargs["params"]["latitude"], place.latitude)
        self.assertIs(fc.place, place)


class ValidateCityTests(unittest.TestCase):
    def test_trims_and_accepts(self):
        self.assertEqual(validate_city("  Cape Town "), "Cape Town")

    def test_blank_or_missing_is_an_input_error(self):
        for value in ("", "   ", None):
            with self.subTest(value=value):
                with self.assertRaises(WeatherError) as ctx:
                    validate_city(value)
                self.assertEqual(ctx.exception.kind, ErrorKind.INPUT)
                self.assertEqual(str(ctx.exception), EMPTY_CITY_MESSAGE)
                self.assertFalse(ctx.exception.retryable)


if __name__ == "__main__":
    unittest.main()


class HttpClientTests(unittest.TestCase):
    def test_retry_waits_with_the_injected_sleep(self):
        waits = []
        get = mock.Mock(side_effect=[FakeResponse({}, 503), FakeResponse({"ok": 1})])
        client = HttpClient(get, retry_delay=0.25, sleep=waits.append)
        self.assertEqual(client.get_json("https://x", {}), {"ok": 1})
        self.assertEqual(waits, [0.25])

    def test_timeout_is_passed_to_every_request(self):
        get = mock.Mock(return_value=FakeResponse({}))
        HttpClient(get, timeout=4).get_json("https://x", {"a": 1})
        get.assert_called_once_with("https://x", params={"a": 1}, timeout=4)

    def test_single_attempt_means_no_retry(self):
        get = mock.Mock(return_value=FakeResponse({}, 503))
        with self.assertRaises(WeatherError):
            HttpClient(get, attempts=1, sleep=lambda s: None).get_json("https://x", {})
        self.assertEqual(get.call_count, 1)

    def test_attempts_must_be_positive(self):
        with self.assertRaises(ValueError):
            HttpClient(mock.Mock(), attempts=0)

    def test_error_message_ignores_non_object_bodies(self):
        self.assertEqual(http_error_message(FakeResponse(["not", "a", "dict"], 400)),
                         "The weather service returned an error (400).")


class GeocodeValidationTests(unittest.TestCase):
    def test_geocode_rejects_blank_names_without_a_request(self):
        with fake_http() as (get, svc):
            with self.assertRaises(WeatherError) as ctx:
                svc.geocoder.geocode("  ")
        self.assertEqual(ctx.exception.kind, ErrorKind.INPUT)
        get.assert_not_called()
