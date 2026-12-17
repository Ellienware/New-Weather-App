"""Every conversion, every unit, edge cases and rounding.

Expected values come from the unit definitions (1 mile = 1.609344 km exactly,
1 in = 25.4 mm, 1 m/s = 3.6 km/h, 1 inHg = 33.8638866667 hPa), never from the
code under test.
"""

import dataclasses
import unittest
from decimal import Decimal

import fixtures  # noqa: F401  (puts the project on sys.path)
from weather_dashboard.utils import unit_converter as convert
from weather_dashboard.utils.unit_converter import (
    FIELD_TYPES,
    IMPERIAL_UNITS,
    METRIC_UNITS,
    PRECISION,
    SYMBOLS,
    DistanceUnit,
    PrecipitationUnit,
    PressureUnit,
    TemperatureUnit,
    UnitSettings,
    WindSpeedUnit,
    round_half_up,
    round_to,
)

ALL_UNITS = [u for kind in FIELD_TYPES.values() for u in kind]


class TemperatureTests(unittest.TestCase):
    def test_reference_points(self):
        cases = {0: 32, 100: 212, -40: -40, 37: 98.6, -17.77777777777778: 0, -273.15: -459.67}
        for celsius, fahrenheit in cases.items():
            with self.subTest(celsius=celsius):
                self.assertAlmostEqual(convert.celsius_to_fahrenheit(celsius), fahrenheit, places=9)

    def test_dispatcher(self):
        self.assertEqual(convert.temperature(25), 25)  # default: Celsius, unchanged
        self.assertEqual(convert.temperature(25, TemperatureUnit.CELSIUS), 25)
        self.assertEqual(convert.temperature(25, TemperatureUnit.FAHRENHEIT), 77)
        self.assertEqual(convert.temperature(25, "fahrenheit"), 77)  # plain strings work

    def test_is_linear_and_monotonic(self):
        values = [convert.celsius_to_fahrenheit(c) for c in range(-50, 51)]
        steps = {round(b - a, 9) for a, b in zip(values, values[1:], strict=False)}
        self.assertEqual(steps, {1.8})


class WindSpeedTests(unittest.TestCase):
    def test_mph(self):
        self.assertAlmostEqual(convert.kmh_to_mph(1.609344), 1)
        self.assertAlmostEqual(convert.kmh_to_mph(100), 62.13711922, places=8)
        self.assertEqual(convert.kmh_to_mph(0), 0)

    def test_metres_per_second(self):
        self.assertAlmostEqual(convert.kmh_to_ms(3.6), 1)
        self.assertAlmostEqual(convert.kmh_to_ms(36), 10)
        self.assertAlmostEqual(convert.kmh_to_ms(100), 27.7777777778)
        self.assertEqual(convert.kmh_to_ms(0), 0)

    def test_dispatcher_covers_every_unit(self):
        self.assertEqual(convert.wind_speed(36, WindSpeedUnit.KMH), 36)
        self.assertAlmostEqual(convert.wind_speed(36, WindSpeedUnit.MPH), 36 / 1.609344)
        self.assertAlmostEqual(convert.wind_speed(36, WindSpeedUnit.MS), 10)
        self.assertAlmostEqual(convert.wind_speed(36, "ms"), 10)


class PrecipitationTests(unittest.TestCase):
    def test_inches(self):
        self.assertAlmostEqual(convert.mm_to_inches(25.4), 1)
        self.assertAlmostEqual(convert.mm_to_inches(1), 0.0393700787)
        self.assertEqual(convert.mm_to_inches(0), 0)

    def test_dispatcher(self):
        self.assertEqual(convert.precipitation(12.7), 12.7)
        self.assertAlmostEqual(convert.precipitation(12.7, PrecipitationUnit.INCH), 0.5)


class PressureTests(unittest.TestCase):
    def test_inhg(self):
        self.assertAlmostEqual(convert.hpa_to_inhg(33.8638866667), 1)
        self.assertAlmostEqual(convert.hpa_to_inhg(1013.25), 29.9213, places=4)  # standard atmosphere

    def test_dispatcher(self):
        self.assertEqual(convert.pressure(1013.25), 1013.25)
        self.assertAlmostEqual(convert.pressure(1013.25, PressureUnit.INHG), 29.9213, places=4)


class DistanceTests(unittest.TestCase):
    def test_km_and_miles(self):
        self.assertEqual(convert.metres_to_km(2500), 2.5)
        self.assertAlmostEqual(convert.metres_to_miles(1609.344), 1)
        self.assertEqual(convert.metres_to_miles(0), 0)

    def test_dispatcher(self):
        self.assertEqual(convert.distance(1500), 1.5)  # default: km
        self.assertAlmostEqual(convert.distance(1609.344, DistanceUnit.MILE), 1)


class UnknownUnitTests(unittest.TestCase):
    def test_unknown_units_raise_instead_of_showing_a_wrong_number(self):
        calls = [
            lambda: convert.temperature(20, "kelvin"),
            lambda: convert.wind_speed(10, "knots"),
            lambda: convert.precipitation(1, "cm"),
            lambda: convert.pressure(1000, "mbar"),
            lambda: convert.distance(1000, "yards"),
            lambda: convert.wind_speed(10, TemperatureUnit.CELSIUS),  # right type of value, wrong measurement
        ]
        for call in calls:
            with self.subTest(call=call):
                with self.assertRaises(ValueError):
                    call()


class RoundingTests(unittest.TestCase):
    def test_round_half_up_fixes_bankers_rounding(self):
        self.assertEqual(round_half_up(22.5), 23)
        self.assertEqual(round_half_up(23.5), 24)
        self.assertEqual(round_half_up(-1.5), -2)
        self.assertEqual(round_half_up(-0.2), 0)

    def test_round_half_up_edges(self):
        # A list, not a dict: -0.0 and 0 would collide as dict keys.
        cases = [(0.5, 1), (2.5, 3), (-0.5, -1), (-2.5, -3), (0.49999999999999994, 0),
                 (0.0, 0), (-0.0, 0), (1e15 + 0.5, 10**15 + 1)]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(round_half_up(value), expected)

    def test_halves_round_away_from_zero_on_the_decimal_value(self):
        cases = [(1.25, 1, "1.3"), (2.675, 2, "2.68"), (1.005, 2, "1.01"), (0.05, 1, "0.1"),
                 (-1.25, 1, "-1.3"), (12.34, 1, "12.3"), (12.35, 1, "12.4"), (7, 2, "7.00")]
        for value, places, expected in cases:
            with self.subTest(value=value, places=places):
                self.assertEqual(round_to(value, places), Decimal(expected))
        # Python's round() disagrees on exactly these inputs, which is why it isn't used.
        self.assertEqual(round(2.675, 2), 2.67)

    def test_never_negative_zero(self):
        for value in (-0.0, -0.04, -0.4, -1e-12):
            with self.subTest(value=value):
                places = 1 if value == -0.04 else 0
                self.assertFalse(round_to(value, places).is_signed())
                self.assertFalse(str(round_to(value, places)).startswith("-"))

    def test_negative_places_are_rejected(self):
        with self.assertRaises(ValueError):
            round_to(1.5, -1)


class SymbolAndPrecisionTests(unittest.TestCase):
    def test_every_unit_has_a_symbol_and_a_precision(self):
        for unit in ALL_UNITS:
            with self.subTest(unit=unit):
                self.assertIn(unit, SYMBOLS)
                self.assertIn(unit, PRECISION)

    def test_symbols(self):
        expected = {"celsius": "°C", "fahrenheit": "°F", "kmh": "km/h", "mph": "mph", "ms": "m/s",
                    "mm": "mm", "inch": "in", "hpa": "hPa", "inhg": "inHg", "km": "km", "mile": "mi"}
        self.assertEqual({u.value: convert.symbol(u) for u in ALL_UNITS}, expected)


class UnitSettingsTests(unittest.TestCase):
    def test_sensible_defaults_are_metric(self):
        units = UnitSettings()
        self.assertEqual(units, METRIC_UNITS)
        self.assertEqual(
            (units.temperature, units.wind_speed, units.precipitation, units.pressure, units.distance),
            (TemperatureUnit.CELSIUS, WindSpeedUnit.KMH, PrecipitationUnit.MM,
             PressureUnit.HPA, DistanceUnit.KM),
        )

    def test_imperial_preset(self):
        self.assertEqual(IMPERIAL_UNITS.to_dict(), {
            "temperature": "fahrenheit", "wind_speed": "mph", "precipitation": "inch",
            "pressure": "inhg", "distance": "mile",
        })

    def test_strings_are_converted_and_validated(self):
        units = UnitSettings(wind_speed="ms", pressure="inhg")
        self.assertIs(units.wind_speed, WindSpeedUnit.MS)
        self.assertIs(units.pressure, PressureUnit.INHG)
        with self.assertRaises(ValueError):
            UnitSettings(wind_speed="knots")

    def test_immutable(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            METRIC_UNITS.temperature = TemperatureUnit.FAHRENHEIT

    def test_dict_round_trip_for_every_combination(self):
        combos = 0
        for t in TemperatureUnit:
            for w in WindSpeedUnit:
                for p in PrecipitationUnit:
                    for pr in PressureUnit:
                        for d in DistanceUnit:
                            units = UnitSettings(t, w, p, pr, d)
                            self.assertEqual(UnitSettings.from_dict(units.to_dict()), units)
                            combos += 1
        self.assertEqual(combos, 2 * 3 * 2 * 2 * 2)

    def test_from_dict_is_tolerant_per_measurement(self):
        units = UnitSettings.from_dict({"temperature": "fahrenheit", "wind_speed": "knots", "pressure": 5})
        self.assertEqual(units, UnitSettings(temperature=TemperatureUnit.FAHRENHEIT))
        for bad in (None, "imperial", [], 42):
            with self.subTest(bad=bad):
                self.assertEqual(UnitSettings.from_dict(bad), METRIC_UNITS)

    def test_legacy_single_switch(self):
        self.assertEqual(UnitSettings.from_legacy("imperial"), IMPERIAL_UNITS)
        for value in ("metric", None, "kelvin", 1):
            with self.subTest(value=value):
                self.assertEqual(UnitSettings.from_legacy(value), METRIC_UNITS)


if __name__ == "__main__":
    unittest.main()
