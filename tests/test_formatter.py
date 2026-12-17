import unittest
from datetime import datetime, timedelta, timezone

import fixtures  # noqa: F401  (puts the project on sys.path)
from weather_dashboard.utils import formatter as f
from weather_dashboard.utils.unit_converter import (
    DistanceUnit,
    PrecipitationUnit,
    PressureUnit,
    TemperatureUnit,
    WindSpeedUnit,
)

C, F = TemperatureUnit.CELSIUS, TemperatureUnit.FAHRENHEIT


class NumberFormatTests(unittest.TestCase):
    def test_temp_metric(self):
        self.assertEqual(f.temp(22.6), "23°")
        self.assertEqual(f.temp(22.4, C, with_unit=True), "22°C")
        self.assertEqual(f.temp(-1.2), "-1°")
        self.assertEqual(f.temp(None), "—")

    def test_temp_imperial(self):
        self.assertEqual(f.temp(22.4, F, with_unit=True), "72°F")
        self.assertEqual(f.temp(0, F), "32°")
        self.assertEqual(f.temp(-40, F), "-40°")

    def test_wind_and_pressure_units(self):
        self.assertEqual(f.wind(12.3), "12.3 km/h")
        self.assertEqual(f.wind(12.0), "12 km/h")
        self.assertEqual(f.wind(12.3, WindSpeedUnit.MPH), "7.6 mph")
        self.assertEqual(f.pressure(1015.4), "1015 hPa")
        self.assertEqual(f.pressure(1015.4, PressureUnit.INHG), "29.98 inHg")
        self.assertEqual(f.wind(None), "—")
        self.assertEqual(f.pressure(None), "—")

    def test_percent_uv_clock_weekday(self):
        self.assertEqual(f.percent(30), "30%")
        self.assertEqual(f.percent(None), "—")
        self.assertEqual(f.uv(9.6), "10")
        self.assertEqual(f.uv(None), "—")
        self.assertEqual(f.clock("2026-11-29T05:12"), "05:12")
        self.assertEqual(f.clock(None), "—")
        self.assertEqual(f.weekday("2026-11-30"), "Mon")
        self.assertEqual(f.weekday("not-a-date"), "not-a-date")


class CategoryAndUnitFormatTests(unittest.TestCase):
    def test_compass(self):
        cases = {0: "N", 11.2: "N", 11.3: "NNE", 90: "E", 225: "SW", 348.8: "N", 359: "N", 360: "N", -90: "W"}
        for degrees, expected in cases.items():
            with self.subTest(degrees=degrees):
                self.assertEqual(f.compass(degrees), expected)
        self.assertEqual(f.compass(None), "—")

    def test_precipitation(self):
        self.assertEqual(f.precipitation(0), "0 mm")
        self.assertEqual(f.precipitation(1.25), "1.3 mm")  # half-up (round() gave 1.2)
        self.assertEqual(f.precipitation(12.4), "12.4 mm")
        self.assertEqual(f.precipitation(12.7, PrecipitationUnit.INCH), "0.50 in")
        self.assertEqual(f.precipitation(None), "—")

    def test_visibility(self):
        self.assertEqual(f.visibility(24140), "24 km")
        self.assertEqual(f.visibility(4500), "4.5 km")
        self.assertEqual(f.visibility(24140, DistanceUnit.MILE), "15 mi")
        self.assertEqual(f.visibility(800, DistanceUnit.MILE), "0.5 mi")
        self.assertEqual(f.visibility(None), "—")

    def test_duration(self):
        self.assertEqual(f.duration(49500), "13h 45m")
        self.assertEqual(f.duration(3599), "1h 00m")  # rounds to the minute
        self.assertEqual(f.duration(0), "0h 00m")
        self.assertEqual(f.duration(None), "—")

    def test_uv_bands_follow_who_categories(self):
        cases = {0: "Low", 2.4: "Low", 2.5: "Moderate", 5: "Moderate", 6: "High", 7: "High",
                 8: "Very high", 10: "Very high", 11: "Extreme", 14: "Extreme"}
        for value, expected in cases.items():
            with self.subTest(uv=value):
                self.assertEqual(f.uv_level(value), expected)
        self.assertEqual(f.uv_level(None), "—")

    def test_aqi_bands_follow_us_epa_categories(self):
        cases = {0: "Good", 50: "Good", 51: "Moderate", 100: "Moderate",
                 101: "Unhealthy for sensitive groups", 150: "Unhealthy for sensitive groups",
                 151: "Unhealthy", 201: "Very unhealthy", 300: "Very unhealthy", 301: "Hazardous"}
        for value, expected in cases.items():
            with self.subTest(aqi=value):
                self.assertEqual(f.aqi_level(value), expected)

    def test_concentration_and_whole(self):
        self.assertEqual(f.concentration(8.44), "8.4 µg/m³")
        self.assertEqual(f.whole(42.5), "43")
        self.assertEqual((f.concentration(None), f.whole(None)), ("—", "—"))


class TimeAndChartNumberTests(unittest.TestCase):
    def test_temp_number_matches_the_label(self):
        for celsius in (22.5, -1.5, 0, 37.7):
            for units in TemperatureUnit:
                with self.subTest(c=celsius, units=units):
                    self.assertEqual(f"{f.temp_number(celsius, units)}°", f.temp(celsius, units))
        self.assertIsNone(f.temp_number(None))

    def test_freshness(self):
        t0 = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)
        cases = {0: "just now", 59: "just now", 60: "1 min ago", 59 * 60: "59 min ago",
                 3600: "1 h ago", 5 * 3600 + 59: "5 h ago", 86400: "1 d ago", -300: "just now"}
        for seconds, expected in cases.items():
            with self.subTest(seconds=seconds):
                self.assertEqual(f.freshness(t0, t0 + timedelta(seconds=seconds)), expected)
        self.assertEqual(f.freshness(None, t0), "")

    def test_headings(self):
        self.assertEqual(f.hours_title(24), "Next 24 hours")
        self.assertEqual(f.hours_title(1), "Next hour")
        self.assertEqual(f.days_title(5), "5-day forecast")


if __name__ == "__main__":
    unittest.main()


class UnitDisplayTests(unittest.TestCase):
    """Each unit's precision and symbol, at the rounding boundaries."""

    def test_temperature(self):
        cases = [(22.5, C, "23°C"), (-0.4, C, "0°C"), (-0.5, C, "-1°C"), (0, F, "32°F"),
                 (-17.8, F, "0°F"), (-17.5, F, "1°F"), (37, F, "99°F"), (-40, F, "-40°F")]
        for celsius, unit, expected in cases:
            with self.subTest(celsius=celsius, unit=unit):
                self.assertEqual(f.temp(celsius, unit, with_unit=True), expected)

    def test_wind_speed(self):
        K, M, S = WindSpeedUnit.KMH, WindSpeedUnit.MPH, WindSpeedUnit.MS
        cases = [(0, K, "0 km/h"), (12.25, K, "12.3 km/h"), (12.0, K, "12 km/h"),
                 (0, M, "0 mph"), (1.609344, M, "1 mph"), (100, M, "62.1 mph"),
                 (0, S, "0 m/s"), (36, S, "10 m/s"), (1, S, "0.3 m/s"), (100, S, "27.8 m/s"),
                 (0.17, S, "0 m/s")]
        for kmh, unit, expected in cases:
            with self.subTest(kmh=kmh, unit=unit):
                self.assertEqual(f.wind(kmh, unit), expected)

    def test_precipitation(self):
        MM, IN = PrecipitationUnit.MM, PrecipitationUnit.INCH
        cases = [(0, MM, "0 mm"), (0.04, MM, "0 mm"), (0.05, MM, "0.1 mm"), (2.0, MM, "2 mm"),
                 (0, IN, "0.00 in"), (25.4, IN, "1.00 in"), (0.127, IN, "0.01 in"), (0.1, IN, "0.00 in")]
        for mm, unit, expected in cases:
            with self.subTest(mm=mm, unit=unit):
                self.assertEqual(f.precipitation(mm, unit), expected)

    def test_pressure(self):
        HPA, INHG = PressureUnit.HPA, PressureUnit.INHG
        cases = [(1013.25, HPA, "1013 hPa"), (1013.5, HPA, "1014 hPa"), (1013.25, INHG, "29.92 inHg"),
                 (1015.92, INHG, "30.00 inHg"), (980, INHG, "28.94 inHg")]
        for hpa, unit, expected in cases:
            with self.subTest(hpa=hpa, unit=unit):
                self.assertEqual(f.pressure(hpa, unit), expected)

    def test_visibility(self):
        KM, MI = DistanceUnit.KM, DistanceUnit.MILE
        cases = [(9940, KM, "9.9 km"), (9950, KM, "10 km"), (10_400, KM, "10 km"), (0, KM, "0 km"),
                 (16_093.44, MI, "10 mi"), (1609.344, MI, "1 mi"), (500, MI, "0.3 mi")]
        for metres, unit, expected in cases:
            with self.subTest(metres=metres, unit=unit):
                self.assertEqual(f.visibility(metres, unit), expected)

    def test_unusable_numbers_show_a_dash_in_every_unit(self):
        for value in (None, float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                self.assertEqual(f.temp(value, F), "—")
                self.assertIsNone(f.temp_number(value, F))
                self.assertEqual(f.wind(value, WindSpeedUnit.MS), "—")
                self.assertEqual(f.precipitation(value, PrecipitationUnit.INCH), "—")
                self.assertEqual(f.pressure(value, PressureUnit.INHG), "—")
                self.assertEqual(f.visibility(value, DistanceUnit.MILE), "—")

    def test_number_helper(self):
        self.assertEqual(f.number(12.0, 1), "12")
        self.assertEqual(f.number(0.5, 2, keep_zeros=True), "0.50")
        self.assertEqual(f.number(-0.04, 1), "0")
        self.assertEqual(f.number(2.675, 2), "2.68")
