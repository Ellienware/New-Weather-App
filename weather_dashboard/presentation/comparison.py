from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from ..models import CityWeather, LoadStatus, WeatherData
from ..utils import formatter as fmt
from ..utils import unit_converter as convert
from ..utils.formatter import DASH
from ..utils.unit_converter import METRIC_UNITS, UnitSettings, round_half_up
from ..utils.weather_codes import UNKNOWN, describe

LOADING_CELL = "…"


@dataclass(frozen=True)
class ComparisonColumn:
    key: str
    name: str
    region: str
    icon: str
    description: str
    status: LoadStatus
    message: str = "" 
    retryable: bool = False
    has_data: bool = False 


@dataclass(frozen=True)
class ComparisonRow:
    key: str
    label: str
    values: tuple[str, ...]
    highest: frozenset[int] = frozenset()
    lowest: frozenset[int] = frozenset()
    difference: str = ""


@dataclass(frozen=True)
class ComparisonTable:
    columns: tuple[ComparisonColumn, ...]
    rows: tuple[ComparisonRow, ...]


# ---- Measurements -----------------------------------------------------------------------
@dataclass(frozen=True)
class Measurement:
    key: str
    label: str
    read: Callable[[WeatherData], float | None]
    kind: str  


def _today(field: str) -> Callable[[WeatherData], float | None]:
 
    return lambda data: getattr(data.daily[0], field) if data.daily else None


MEASUREMENTS: tuple[Measurement, ...] = (
    Measurement("temperature", "Temperature", lambda d: d.current.temperature, "temperature"),
    Measurement("feels_like", "Feels like", lambda d: d.current.feels_like, "temperature"),
    Measurement("high", "Today's high", _today("temp_max"), "temperature"),
    Measurement("low", "Today's low", _today("temp_min"), "temperature"),
    Measurement("humidity", "Humidity", lambda d: d.current.humidity, "percent"),
    Measurement("wind", "Wind", lambda d: d.current.wind_speed, "wind"),
    Measurement("precipitation", "Rain today", _today("precipitation_sum"), "precipitation"),
    Measurement("uv", "UV index (max)", _today("uv_index"), "index"),
)


def _formatted(value: float | None, kind: str, units: UnitSettings) -> str:
    if kind == "temperature":
        return fmt.temp(value, units.temperature, with_unit=True)
    if kind == "wind":
        return fmt.wind(value, units.wind_speed)
    if kind == "precipitation":
        return fmt.precipitation(value, units.precipitation)
    if kind == "percent":
        return fmt.percent(value)
    return fmt.whole(value)


def _shown_number(value: float | None, kind: str, units: UnitSettings) -> Decimal | None:

    if fmt.is_missing(value):
        return None
    if kind == "temperature":
        return Decimal(round_half_up(convert.temperature(value, units.temperature)))
    if kind == "wind":
        return fmt.display_number(convert.wind_speed(value, units.wind_speed), units.wind_speed)
    if kind == "precipitation":
        unit = units.precipitation
        return fmt.display_number(convert.precipitation(value, unit), unit)
    return Decimal(round_half_up(value))


def _difference_text(amount: Decimal, kind: str, units: UnitSettings) -> str:
    if kind == "temperature":
        return f"{amount}{convert.symbol(units.temperature)}"
    if kind == "wind":
        return fmt.measurement(float(amount), units.wind_speed)
    if kind == "precipitation":
        return fmt.measurement(float(amount), units.precipitation)
    if kind == "percent":
        return f"{amount}%"
    return str(amount)


def extremes(numbers: Sequence[Decimal | None]) -> tuple[frozenset[int], frozenset[int]]:

    known = [(i, n) for i, n in enumerate(numbers) if n is not None]
    if len(known) < 2:
        return frozenset(), frozenset()
    top = max(n for _, n in known)
    bottom = min(n for _, n in known)
    if top == bottom:
        return frozenset(), frozenset()
    return (frozenset(i for i, n in known if n == top),
            frozenset(i for i, n in known if n == bottom))


def difference(numbers: Sequence[Decimal | None]) -> Decimal | None:

    known = [n for n in numbers if n is not None]
    if len(known) < 2:
        return None
    return max(known) - min(known)


def _column(entry: CityWeather) -> ComparisonColumn:
    data = entry.data
    description, icon = describe(data.current.weather_code, data.current.is_day) if data else ("", UNKNOWN[1])
    return ComparisonColumn(
        key=entry.place.key,
        name=entry.place.name,
        region=entry.place.region,
        icon=icon,
        description=description,
        status=entry.status,
        message=str(entry.error) if entry.error else "",
        retryable=bool(entry.error and entry.error.retryable),
        has_data=data is not None,
    )


def _cell(entry: CityWeather, measurement: Measurement, units: UnitSettings) -> str:
    if entry.data is None:
        return LOADING_CELL if entry.status in (LoadStatus.LOADING, LoadStatus.IDLE) else DASH
    return _formatted(measurement.read(entry.data), measurement.kind, units)


def build_comparison(entries: Sequence[CityWeather], units: UnitSettings = METRIC_UNITS) -> ComparisonTable:

    rows = []
    for m in MEASUREMENTS:
        numbers = [
            _shown_number(m.read(e.data), m.kind, units) if e.data is not None else None for e in entries
        ]
        highest, lowest = extremes(numbers)
        spread = difference(numbers)
        rows.append(
            ComparisonRow(
                key=m.key,
                label=m.label,
                values=tuple(_cell(e, m, units) for e in entries),
                highest=highest,
                lowest=lowest,
                difference="" if spread is None else _difference_text(spread, m.kind, units),
            )
        )
    return ComparisonTable(columns=tuple(_column(e) for e in entries), rows=tuple(rows))
