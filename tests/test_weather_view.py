import json
import unittest
from dataclasses import asdict, replace
from datetime import datetime, timezone

from fixtures import PLACE, PROJECT_DIR, make_forecast, make_payload
from weather_dashboard.models import AirQuality, CurrentWeather, WeatherData
from weather_dashboard.presentation.weather_view import build_weather_view
from weather_dashboard.services.parsers import parse_weather_data
from weather_dashboard.utils import unit_converter as convert
from weather_dashboard.utils.unit_converter import (
    IMPERIAL_UNITS,
    METRIC_UNITS,
    DistanceUnit,
    PrecipitationUnit,
    PressureUnit,
    TemperatureUnit,
    UnitSettings,
    WindSpeedUnit,
    round_half_up,
    round_to,
    symbol,
)

GOLDEN_FILE = PROJECT_DIR / "tests" / "golden_view.json"


class WeatherViewTests(unittest.TestCase):
    def setUp(self):
        self.view = build_weather_view(make_forecast())

    def test_hourly_labels(self):
        self.assertEqual(self.view.hourly[0].time, "Now")
        self.assertEqual(self.view.hourly[1].time, "11:00")
        self.assertEqual(len(self.view.hourly), 24)

    def test_daily_labels(self):
        # 2026-11-29 is a Sunday
        self.assertEqual([d.day for d in self.view.daily], ["Today", "Mon", "Tue", "Wed", "Thu"])
        self.assertEqual(self.view.daily[3].min, "-1°")

    def test_units_change_the_strings_not_the_data(self):
        imperial = build_weather_view(make_forecast(), IMPERIAL_UNITS)
        self.assertEqual(imperial.temp, "72°F")
        self.assertEqual(imperial.wind, "7.6 mph")
        self.assertEqual(self.view.temp, "22°C")

    def test_date_and_updated_use_the_city_clock(self):
        # 23:30 UTC is already 01:30 the next day at UTC+2.
        now = datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc)
        view = build_weather_view(make_forecast(), now_utc=now)
        self.assertEqual(view.date_label, "Monday, 30 November")
        self.assertEqual(view.updated_label, "Updated 01:30 · local time")

    def test_updated_label_is_the_fetch_time_and_survives_reformatting(self):
        fetched = datetime(2026, 11, 29, 8, 45, tzinfo=timezone.utc)  # 10:45 at UTC+2
        fc = parse_weather_data(PLACE, make_payload(), fetched_at=fetched)
        later = datetime(2026, 11, 29, 11, 0, tzinfo=timezone.utc)
        metric = build_weather_view(fc, METRIC_UNITS, now_utc=later)
        imperial = build_weather_view(fc, IMPERIAL_UNITS, now_utc=later)
        self.assertEqual(metric.updated_label, "Updated 10:45 · local time")
        self.assertEqual(imperial.updated_label, metric.updated_label)
        self.assertEqual(metric.date_label, "Sunday, 29 November")  # date stays "today"

    def test_now_label_and_rain_chance_only_for_the_current_hour(self):
        payload = make_payload()
        # Drop 10:00 from the data, so the first hour shown is 11:00, not "now".
        for key, values in payload["hourly"].items():
            payload["hourly"][key] = values[:10] + values[11:]
        view = build_weather_view(parse_weather_data(PLACE, payload))
        self.assertEqual(view.hourly[0].time, "11:00")
        self.assertEqual(view.rain_chance, "—")

    def test_new_current_and_daily_fields(self):
        v = self.view
        self.assertEqual((v.wind_direction, v.wind_degrees, v.gusts), ("SW", 225, "25.2 km/h"))
        self.assertEqual((v.precipitation, v.cloud_cover, v.visibility), ("0.4 mm", "40%", "24 km"))
        self.assertEqual((v.dew_point, v.uv_now, v.uv_level), ("17°C", "6", "Very high"))  # max 9.6
        self.assertEqual(
            (v.daily[2].precipitation, v.daily[2].wind_max, v.daily[0].daylight),
            ("12.4 mm", "35.5 km/h", "13h 45m"),
        )

    def test_new_fields_follow_units(self):
        v = build_weather_view(make_forecast(), IMPERIAL_UNITS)
        self.assertEqual((v.gusts, v.precipitation, v.visibility, v.dew_point),
                         ("15.7 mph", "0.02 in", "15 mi", "62°F"))
        self.assertEqual(v.daily[2].precipitation, "0.49 in")

    def test_air_quality_is_optional(self):
        self.assertFalse(self.view.has_air_quality)
        self.assertEqual((self.view.aqi, self.view.aqi_level, self.view.pm2_5), ("—", "—", "—"))
        with_air = replace(make_forecast(), air_quality=AirQuality(us_aqi=42, pm2_5=8.4, pm10=15.0))
        v = build_weather_view(with_air)
        self.assertTrue(v.has_air_quality)
        self.assertEqual((v.aqi, v.aqi_level, v.pm2_5, v.pm10), ("42", "Good", "8.4 µg/m³", "15 µg/m³"))
        partial = build_weather_view(replace(make_forecast(), air_quality=AirQuality(pm10=3)))
        self.assertEqual((partial.has_air_quality, partial.aqi, partial.aqi_level), (True, "—", "—"))

    def test_missing_values_degrade_to_dashes(self):
        bare = WeatherData(PLACE, CurrentWeather(time="2026-11-29T10:45"))
        view = build_weather_view(bare)
        fields = ("wind_direction", "gusts", "precipitation", "visibility", "dew_point", "uv_level", "aqi")
        for field in fields:
            self.assertEqual(getattr(view, field), "—", field)
        self.assertEqual(view.temp, "—")
        self.assertEqual(view.description, "Unknown conditions")
        self.assertEqual((view.rain_chance, view.sunrise, view.today_max), ("—", "—", "—"))
        self.assertEqual((view.hourly, view.daily), ((), ()))


    def test_numeric_view_values_follow_units(self):
        metric = build_weather_view(make_forecast())
        imperial = build_weather_view(make_forecast(), IMPERIAL_UNITS)
        self.assertEqual((metric.hourly[0].temp_value, metric.hourly[0].rain_value), (20, 10))
        self.assertEqual(imperial.hourly[0].temp_value, 68)
        self.assertEqual((metric.daily[0].min_value, metric.daily[0].max_value), (15, 24))
        self.assertEqual(metric.daily[0].uv_level, "Very high")


class GoldenTests(unittest.TestCase):
    """Output captured from the pre-refactor app (metric units) must not change,
    except for the fixes listed in INTENTIONAL_CHANGES."""

    # Old Python round() turned 12.5 into "12°"; round-half-up now gives "13°".
    # The redesign gave conditions more distinct icons: partly cloudy shows the sun
    # behind a cloud, thunderstorms a storm cloud (shape, not just colour).
    INTENTIONAL_CHANGES = {
        ("daily", 2, "min"): "13°",
        ("icon", None, None): "WB_CLOUDY",
        ("daily", 4, "icon"): "THUNDERSTORM",
    }

    def test_matches_pre_refactor_output(self):
        golden = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))
        for (field, index, key), value in self.INTENTIONAL_CHANGES.items():
            if index is None:
                golden[field] = value
            else:
                golden[field][index][key] = value

        payload = make_payload()  # no is_day data -> daytime icons, like the old app
        del payload["current"]["is_day"], payload["hourly"]["is_day"]
        view = build_weather_view(parse_weather_data(PLACE, payload))
        actual = asdict(view)
        actual["hourly"] = [asdict(h) for h in view.hourly]
        actual["daily"] = [asdict(d) for d in view.daily]
        for key, expected in golden.items():
            with self.subTest(field=key):
                got = actual.get(key)
                if isinstance(expected, list):
                    # Rows may gain NEW fields; every original field must be unchanged.
                    self.assertEqual(len(got), len(expected))
                    got = [{k: row.get(k) for k in want} for row, want in zip(got, expected, strict=True)]
                self.assertEqual(got, expected)


if __name__ == "__main__":
    unittest.main()


class UnitConsistencyTests(unittest.TestCase):
    """Every unit combination: each value uses its measurement's unit, nothing is
    mixed, and each figure equals converting the source value (nothing hardcoded)."""

    WIND_FIELDS = ("wind", "gusts")
    TEMP_FIELDS = ("temp", "feels_like", "dew_point")

    def combinations(self):
        for t in TemperatureUnit:
            for w in WindSpeedUnit:
                for p in PrecipitationUnit:
                    for pr in PressureUnit:
                        for d in DistanceUnit:
                            yield UnitSettings(t, w, p, pr, d)

    def test_no_mixed_units_in_any_combination(self):
        data = replace(make_forecast(), air_quality=AirQuality(us_aqi=42, pm2_5=8.4, pm10=15.0))
        checked = 0
        for units in self.combinations():
            view = build_weather_view(data, units)
            with self.subTest(units=units.to_dict()):
                temp_symbol = symbol(units.temperature)
                for name in self.TEMP_FIELDS:
                    self.assertTrue(getattr(view, name).endswith(temp_symbol), name)
                for name in self.WIND_FIELDS:
                    self.assertTrue(getattr(view, name).endswith(" " + symbol(units.wind_speed)), name)
                self.assertTrue(view.pressure.endswith(" " + symbol(units.pressure)))
                self.assertTrue(view.precipitation.endswith(" " + symbol(units.precipitation)))
                self.assertTrue(view.visibility.endswith(" " + symbol(units.distance)))
                for day in view.daily:
                    self.assertTrue(day.wind_max.endswith(" " + symbol(units.wind_speed)))
                    self.assertTrue(day.precipitation.endswith(" " + symbol(units.precipitation)))
                    self.assertTrue(day.min.endswith("°") and day.max.endswith("°"))
                for hour in view.hourly:
                    self.assertTrue(hour.temp.endswith("°"))
                # Any other unit's symbol appearing would be a mix-up.
                wrong_speed = {symbol(u) for u in WindSpeedUnit} - {symbol(units.wind_speed)}
                for text in (view.wind, view.gusts, *(d.wind_max for d in view.daily)):
                    self.assertFalse(any(text.endswith(" " + s) for s in wrong_speed), text)
            checked += 1
        self.assertEqual(checked, 48)

    def test_values_are_converted_from_the_source_data(self):
        data = make_forecast()
        units = UnitSettings("fahrenheit", "ms", "inch", "inhg", "mile")
        view = build_weather_view(data, units)
        cur, day = data.current, data.daily[2]
        self.assertEqual(view.temp, f"{round_half_up(convert.celsius_to_fahrenheit(cur.temperature))}°F")
        self.assertEqual(view.wind, f"{round_to(convert.kmh_to_ms(cur.wind_speed), 1)} m/s")
        self.assertEqual(view.pressure, f"{round_to(convert.hpa_to_inhg(cur.pressure), 2)} inHg")
        self.assertEqual(view.daily[2].precipitation,
                         f"{round_to(convert.mm_to_inches(day.precipitation_sum), 2)} in")
        self.assertEqual(view.daily[2].max_value, round_half_up(convert.celsius_to_fahrenheit(day.temp_max)))
        self.assertEqual(view.hourly[0].temp_value,
                         round_half_up(convert.celsius_to_fahrenheit(data.hourly[0].temperature)))

    def test_defaults_match_the_metric_source_values(self):
        view = build_weather_view(make_forecast())
        self.assertEqual((view.temp, view.wind, view.pressure, view.precipitation, view.visibility),
                         ("22°C", "12.3 km/h", "1015 hPa", "0.4 mm", "24 km"))
