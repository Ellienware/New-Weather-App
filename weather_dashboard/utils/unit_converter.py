"""Measurement units, the user's unit settings, and numeric conversions.

All weather data is stored in metric source units (°C, km/h, mm, hPa, metres)
exactly as Open-Meteo sends it. Conversion happens only for display, so changing
a unit never needs a new download. Numbers in, numbers out: strings are made in
formatter.py.

Conversion factors are the exact definitions:
    1 mile = 1.609344 km, 1 inch = 25.4 mm, 1 m/s = 3.6 km/h,
    1 inHg = 33.8638866667 hPa (at 0 °C), °F = °C × 9/5 + 32.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Any

KM_PER_MILE = 1.609344
MM_PER_INCH = 25.4
KMH_PER_MS = 3.6
HPA_PER_INHG = 33.8638866667


# ---- Units --------------------------------------------------------------------------
class TemperatureUnit(str, Enum):
    CELSIUS = "celsius"
    FAHRENHEIT = "fahrenheit"


class WindSpeedUnit(str, Enum):
    KMH = "kmh"
    MPH = "mph"
    MS = "ms"


class PrecipitationUnit(str, Enum):
    MM = "mm"
    INCH = "inch"


class PressureUnit(str, Enum):
    HPA = "hpa"
    INHG = "inhg"


class DistanceUnit(str, Enum):
    KM = "km"
    MILE = "mile"


Unit = TemperatureUnit | WindSpeedUnit | PrecipitationUnit | PressureUnit | DistanceUnit

SYMBOLS: dict[Enum, str] = {
    TemperatureUnit.CELSIUS: "°C",
    TemperatureUnit.FAHRENHEIT: "°F",
    WindSpeedUnit.KMH: "km/h",
    WindSpeedUnit.MPH: "mph",
    WindSpeedUnit.MS: "m/s",
    PrecipitationUnit.MM: "mm",
    PrecipitationUnit.INCH: "in",
    PressureUnit.HPA: "hPa",
    PressureUnit.INHG: "inHg",
    DistanceUnit.KM: "km",
    DistanceUnit.MILE: "mi",
}

# Decimal places shown, and whether trailing zeros are kept ("0.50 in" vs "12 km/h").
# Imperial rain and pressure are small numbers where the second decimal matters.
PRECISION: dict[Enum, tuple[int, bool]] = {
    TemperatureUnit.CELSIUS: (0, False),
    TemperatureUnit.FAHRENHEIT: (0, False),
    WindSpeedUnit.KMH: (1, False),
    WindSpeedUnit.MPH: (1, False),
    WindSpeedUnit.MS: (1, False),
    PrecipitationUnit.MM: (1, False),
    PrecipitationUnit.INCH: (2, True),
    PressureUnit.HPA: (0, False),
    PressureUnit.INHG: (2, True),
    DistanceUnit.KM: (1, False),
    DistanceUnit.MILE: (1, False),
}


def symbol(unit: Unit) -> str:
    return SYMBOLS[unit]


# ---- User settings ---------------------------------------------------------------------
@dataclass(frozen=True)
class UnitSettings:
    """One unit per kind of measurement. Defaults are metric (°C, km/h, mm, hPa,
    km): the system used in South Africa and most of the world, and Open-Meteo's
    own units, so the default display is exactly what the API reports."""

    temperature: TemperatureUnit = TemperatureUnit.CELSIUS
    wind_speed: WindSpeedUnit = WindSpeedUnit.KMH
    precipitation: PrecipitationUnit = PrecipitationUnit.MM
    pressure: PressureUnit = PressureUnit.HPA
    distance: DistanceUnit = DistanceUnit.KM

    def __post_init__(self) -> None:
        # Accept plain strings ("mph") and reject anything that isn't a known unit.
        for name, kind in FIELD_TYPES.items():
            object.__setattr__(self, name, kind(getattr(self, name)))

    def to_dict(self) -> dict[str, str]:
        return {name: getattr(self, name).value for name in FIELD_TYPES}

    @classmethod
    def from_dict(cls, data: Any) -> UnitSettings:
        """Tolerant: missing or unknown values fall back to the default for that
        measurement only, so one bad entry never resets the others."""
        if not isinstance(data, dict):
            return cls()
        values = {}
        for name, kind in FIELD_TYPES.items():
            try:
                values[name] = kind(data.get(name))
            except ValueError:
                continue
        return cls(**values)

    @classmethod
    def from_legacy(cls, value: Any) -> UnitSettings:
        """Settings saved by earlier versions, which had one metric/imperial switch."""
        return IMPERIAL_UNITS if value == "imperial" else METRIC_UNITS


FIELD_TYPES: dict[str, type[Enum]] = {
    "temperature": TemperatureUnit,
    "wind_speed": WindSpeedUnit,
    "precipitation": PrecipitationUnit,
    "pressure": PressureUnit,
    "distance": DistanceUnit,
}

METRIC_UNITS = UnitSettings()
IMPERIAL_UNITS = UnitSettings(
    temperature=TemperatureUnit.FAHRENHEIT,
    wind_speed=WindSpeedUnit.MPH,
    precipitation=PrecipitationUnit.INCH,
    pressure=PressureUnit.INHG,
    distance=DistanceUnit.MILE,
)


# ---- Rounding ---------------------------------------------------------------------------
def round_to(value: float, places: int = 0) -> Decimal:
    """Round half away from zero to `places` decimals, on the decimal value people
    see: 1.25 -> 1.3 and 2.675 -> 2.68 (Python's round() gives 1.2 and 2.67, because
    it rounds halves to even and works on the binary float). Never returns -0."""
    if places < 0:
        raise ValueError("places must be >= 0")
    rounded = Decimal(repr(float(value))).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return rounded + 0  # turns Decimal("-0") into Decimal("0"); other values unchanged


def round_half_up(value: float) -> int:
    """Nearest whole number, halves away from zero: 22.5 -> 23, -1.5 -> -2."""
    return int(round_to(value, 0))


# ---- Single conversions (metric source -> target) -------------------------------------------
def celsius_to_fahrenheit(celsius: float) -> float:
    return celsius * 9 / 5 + 32


def kmh_to_mph(kmh: float) -> float:
    return kmh / KM_PER_MILE


def kmh_to_ms(kmh: float) -> float:
    return kmh / KMH_PER_MS


def mm_to_inches(mm: float) -> float:
    return mm / MM_PER_INCH


def hpa_to_inhg(hpa: float) -> float:
    return hpa / HPA_PER_INHG


def metres_to_km(metres: float) -> float:
    return metres / 1000


def metres_to_miles(metres: float) -> float:
    return metres / (KM_PER_MILE * 1000)


# ---- Metric source value -> chosen unit -----------------------------------------------------
def temperature(celsius: float, unit: TemperatureUnit = TemperatureUnit.CELSIUS) -> float:
    unit = TemperatureUnit(unit)  # accepts 'mph' etc.; unknown units raise ValueError
    if unit == TemperatureUnit.FAHRENHEIT:
        return celsius_to_fahrenheit(celsius)
    return celsius


def wind_speed(kmh: float, unit: WindSpeedUnit = WindSpeedUnit.KMH) -> float:
    unit = WindSpeedUnit(unit)  # accepts 'mph' etc.; unknown units raise ValueError
    if unit == WindSpeedUnit.MPH:
        return kmh_to_mph(kmh)
    if unit == WindSpeedUnit.MS:
        return kmh_to_ms(kmh)
    return kmh


def precipitation(mm: float, unit: PrecipitationUnit = PrecipitationUnit.MM) -> float:
    unit = PrecipitationUnit(unit)  # accepts 'mph' etc.; unknown units raise ValueError
    if unit == PrecipitationUnit.INCH:
        return mm_to_inches(mm)
    return mm


def pressure(hpa: float, unit: PressureUnit = PressureUnit.HPA) -> float:
    unit = PressureUnit(unit)  # accepts 'mph' etc.; unknown units raise ValueError
    if unit == PressureUnit.INHG:
        return hpa_to_inhg(hpa)
    return hpa


def distance(metres: float, unit: DistanceUnit = DistanceUnit.KM) -> float:
    unit = DistanceUnit(unit)  # accepts 'mph' etc.; unknown units raise ValueError
    if unit == DistanceUnit.MILE:
        return metres_to_miles(metres)
    return metres_to_km(metres)
