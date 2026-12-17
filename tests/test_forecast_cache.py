import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from fixtures import PLACE, make_payload
from weather_dashboard.config import CACHE_MAX_AGE
from weather_dashboard.models import AirQuality
from weather_dashboard.services import forecast_cache
from weather_dashboard.services.parsers import parse_daily, parse_weather_data

FETCHED = datetime(2026, 11, 29, 8, 45, tzinfo=timezone.utc)  # 10:45 in Durban (UTC+2)


def saved(air=None, fetched=FETCHED):
    fc = parse_weather_data(PLACE, make_payload(), fetched_at=fetched)
    return forecast_cache.encode(replace(fc, air_quality=air))


class RoundTripTests(unittest.TestCase):
    def test_round_trip_right_away(self):
        air = AirQuality(us_aqi=42, pm2_5=8.4, pm10=15.0)
        fc = forecast_cache.decode(saved(air), FETCHED)
        self.assertEqual(fc.place, PLACE)
        self.assertEqual(fc.fetched_at, FETCHED)
        self.assertEqual(fc.current.temperature, 22.4)
        self.assertEqual(fc.hourly[0].time, "2026-11-29T10:00")
        self.assertEqual(len(fc.hourly), 24)
        self.assertEqual([d.date for d in fc.daily][:2], ["2026-11-29", "2026-11-30"])
        self.assertEqual(fc.air_quality, air)
        self.assertIsNotNone(fc.raw)

    def test_hours_later_the_hourly_list_starts_at_the_real_current_hour(self):
        fc = forecast_cache.decode(saved(), FETCHED + timedelta(hours=3))  # 13:45 local
        self.assertEqual(fc.hourly[0].time, "2026-11-29T13:00")
        self.assertEqual(fc.daily[0].date, "2026-11-29")
        self.assertEqual(fc.current.time, "2026-11-29T10:45")  # conditions stay honest

    def test_next_day_drops_yesterday(self):
        fc = forecast_cache.decode(saved(), datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc))  # 08:00 local
        self.assertEqual(fc.daily[0].date, "2026-11-30")
        self.assertEqual(len(fc.daily), 5)
        self.assertEqual(fc.hourly[0].time, "2026-11-30T08:00")
        self.assertEqual(len(fc.hourly), 16)  # the fixture only has 48 hours

    def test_air_quality_is_optional_and_sanitised(self):
        self.assertIsNone(forecast_cache.decode(saved(), FETCHED).air_quality)
        record = json.loads(saved())
        record["air"] = {"us_aqi": "high", "pm2_5": True, "pm10": 12}
        fc = forecast_cache.decode(json.dumps(record), FETCHED)
        self.assertEqual(fc.air_quality, AirQuality(pm10=12))


class AgeTests(unittest.TestCase):
    def test_too_old_is_ignored(self):
        self.assertIsNotNone(forecast_cache.decode(saved(), FETCHED + CACHE_MAX_AGE))
        self.assertIsNone(forecast_cache.decode(saved(), FETCHED + CACHE_MAX_AGE + timedelta(minutes=1)))

    def test_clock_that_went_backwards(self):
        self.assertIsNotNone(forecast_cache.decode(saved(), FETCHED - timedelta(minutes=5)))
        self.assertIsNone(forecast_cache.decode(saved(), FETCHED - timedelta(hours=2)))


class SafetyTests(unittest.TestCase):
    def test_cannot_encode_without_raw_data_or_fetch_time(self):
        fc = parse_weather_data(PLACE, make_payload(), fetched_at=FETCHED)
        self.assertIsNone(forecast_cache.encode(replace(fc, raw=None)))
        self.assertIsNone(forecast_cache.encode(replace(fc, fetched_at=None)))

    def test_garbage_never_raises(self):
        good = json.loads(saved())
        broken = [
            None, 42, "", "not json", "[]", "{}",
            json.dumps({**good, "v": 2}),
            json.dumps({**good, "place": {"name": "x"}}),
            json.dumps({**good, "data": []}),
            json.dumps({**good, "data": {"hourly": {}}}),  # no "current"
            json.dumps({**good, "fetched_at": "yesterday"}),
            json.dumps({**good, "fetched_at": "2026-11-29T08:45:00"}),  # no time zone
            json.dumps({k: v for k, v in good.items() if k != "fetched_at"}),
        ]
        for text in broken:
            with self.subTest(text=str(text)[:40]):
                self.assertIsNone(forecast_cache.decode(text, FETCHED))


class ParserAnchorTests(unittest.TestCase):
    def test_parse_daily_from_date(self):
        block = make_payload()["daily"]
        self.assertEqual([d.date for d in parse_daily(block, days=2, from_date="2026-12-01")],
                         ["2026-12-01", "2026-12-02"])
        self.assertEqual(parse_daily(block, from_date="2027-01-01"), ())
        self.assertEqual(parse_daily(block, days=5)[0].date, "2026-11-29")  # unchanged default

    def test_parse_weather_data_keeps_the_raw_response(self):
        data = make_payload()
        self.assertIs(parse_weather_data(PLACE, data).raw, data)


if __name__ == "__main__":
    unittest.main()
