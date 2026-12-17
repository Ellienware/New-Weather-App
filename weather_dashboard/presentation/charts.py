from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum

from ..models import HourlyForecast, WeatherData
from ..utils import formatter as fmt
from ..utils import unit_converter as convert
from ..utils.unit_converter import METRIC_UNITS, UnitSettings, symbol

RAIN_TICKS = (0.0, 25.0, 50.0, 75.0, 100.0)
MAX_TICKS = 5


class ChartKind(str, Enum):
    TEMPERATURE = "temperature"
    FEELS_LIKE = "feels_like"
    RAIN = "rain"
    WIND = "wind"
    DAILY = "daily"


CHART_LABELS: dict[ChartKind, str] = {
    ChartKind.TEMPERATURE: "Temperature",
    ChartKind.FEELS_LIKE: "Feels like",
    ChartKind.RAIN: "Rain",
    ChartKind.WIND: "Wind",
    ChartKind.DAILY: "5 days",
}
DEFAULT_CHART = ChartKind.TEMPERATURE


class SeriesStyle(str, Enum):
    AREA = "area" 
    LINE = "line"
    DASHED = "dashed"
    BAR = "bar"
    RANGE = "range"


class Tone(str, Enum):

    PRIMARY = "primary"
    MUTED = "muted"
    RAIN = "rain"
    WARM = "warm"
    COOL = "cool"


@dataclass(frozen=True)
class Series:
    key: str
    name: str
    values: tuple[float | None, ...]
    style: SeriesStyle
    tone: Tone


@dataclass(frozen=True)
class Axis:
    low: float
    high: float
    ticks: tuple[float, ...]
    labels: tuple[str, ...]


@dataclass(frozen=True)
class DataLabel:


    index: int
    value: float
    text: str
    above: bool = True


@dataclass(frozen=True)
class ChartData:
    kind: ChartKind
    title: str
    subtitle: str  
    summary: str 
    x_labels: tuple[str, ...] = () 
    day_starts: tuple[tuple[int, str], ...] = ()
    series: tuple[Series, ...] = ()
    axis: Axis | None = None
    tooltips: tuple[str, ...] = ()
    data_labels: tuple[DataLabel, ...] = ()
    empty_message: str | None = None 

    @property
    def is_empty(self) -> bool:
        return self.empty_message is not None

    @property
    def count(self) -> int:
        return len(self.x_labels)

    @property
    def legend(self) -> tuple[Series, ...]:

        return self.series if len(self.series) > 1 and self.kind is not ChartKind.DAILY else ()


# ---- Axis -------------------------------------------------------------------------
def nice_step(raw: float, minimum: float = 0.0) -> float:

    if raw <= 0 or not math.isfinite(raw):
        return minimum or 1.0
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw - 1e-12)
    return max(step, minimum)


def _tick_text(value: float, step: float) -> str:
    return fmt.number(value, 0 if float(step).is_integer() else 1)


def nice_axis(
    values: Sequence[float | None],
    *,
    minimum_step: float = 1.0,
    from_zero: bool = False,
    label: Callable[[str], str] = lambda text: text,
    max_ticks: int = MAX_TICKS,
) -> Axis | None:

    known = [v for v in values if v is not None]
    if not known:
        return None
    lo, hi = min(known), max(known)
    if from_zero:
        lo = min(lo, 0.0)
    step = nice_step((hi - lo) / (max_ticks - 1), minimum_step)
    low = math.floor(lo / step + 1e-9) * step
    high = math.ceil(hi / step - 1e-9) * step
    if high - low < step:
        if from_zero and low == 0:
            high = low + step
        else:
            low, high = low - step, high + step
    count = round((high - low) / step) + 1
    ticks = tuple(round(low + i * step, 6) for i in range(count))
    return Axis(low=ticks[0], high=ticks[-1], ticks=ticks,
                labels=tuple(label(_tick_text(t, step)) for t in ticks))


# ---- Shared pieces -----------------------------------------------------------------
def _first_is_now(data: WeatherData) -> bool:
    return bool(data.hourly) and data.hourly[0].time[:13] == data.current.time[:13]


def hour_labels(data: WeatherData) -> tuple[tuple[str, ...], tuple[str, ...], tuple[tuple[int, str], ...]]:

    now = _first_is_now(data)
    axis, prefixes, days = [], [], []
    for i, hour in enumerate(data.hourly):
        clock = fmt.clock(hour.time)
        day = fmt.weekday(hour.time[:10])
        if i == 0 and now:
            axis.append("Now")
            prefixes.append("Now")
        else:
            axis.append(clock)
            prefixes.append(f"{day} {clock}")
        if i > 0 and clock == "00:00":
            days.append((i, day))
    return tuple(axis), tuple(prefixes), tuple(days)


def _extreme(values: Sequence[float | None], highest: bool) -> tuple[int, float] | None:

    known = [(i, v) for i, v in enumerate(values) if v is not None]
    if not known:
        return None
    best = (max if highest else min)(v for _, v in known)
    return next((i, v) for i, v in known if v == best)


def _has_data(values: Sequence[float | None]) -> bool:
    return any(v is not None for v in values)


def _hours_title(data: WeatherData) -> str:
    return fmt.hours_title(len(data.hourly))


def _empty(kind: ChartKind, title: str, subtitle: str, message: str) -> ChartData:
    return ChartData(kind=kind, title=title, subtitle=subtitle, summary="", empty_message=message)


def _hourly(data: WeatherData, read: Callable[[HourlyForecast], float | None]) -> tuple[float | None, ...]:
    return tuple(read(h) for h in data.hourly)


def _whole(value: int | None) -> float | None:
    return None if value is None else float(value)


def _temps(data: WeatherData, units: UnitSettings,
           read: Callable[[HourlyForecast], float | None]) -> tuple[float | None, ...]:

    return tuple(_whole(fmt.temp_number(read(h), units.temperature)) for h in data.hourly)


def _shown(value: float | None, unit: convert.WindSpeedUnit) -> float | None:

    if value is None or fmt.is_missing(value):
        return None
    return float(fmt.display_number(convert.wind_speed(value, unit), unit))


def _rain(value: float | None) -> float | None:
    if value is None or fmt.is_missing(value):
        return None
    return max(0.0, min(100.0, float(value)))


def _when(label: str) -> str:

    return "now" if label == "Now" else f"at {label}"


def _degrees(value: float) -> str:
    return f"{fmt.number(value, 0)}°"


# ---- The five charts ---------------------------------------------------------------------
def temperature_chart(data: WeatherData, units: UnitSettings = METRIC_UNITS) -> ChartData:
    title = "Temperature"
    unit = symbol(units.temperature)
    subtitle = f"{_hours_title(data)} · {unit}"
    values = _temps(data, units, lambda h: h.temperature)
    high, low = _extreme(values, True), _extreme(values, False)
    if high is None or low is None:
        return _empty(ChartKind.TEMPERATURE, title, subtitle, "No hourly temperatures in this forecast.")
    axis_labels, prefixes, days = hour_labels(data)
    labels = [DataLabel(high[0], high[1], _degrees(high[1]), above=True)]
    if low[1] != high[1]:
        labels.append(DataLabel(low[0], low[1], _degrees(low[1]), above=False))
    summary = (f"High {fmt.number(high[1], 0)}{unit} {_when(axis_labels[high[0]])} · "
               f"Low {fmt.number(low[1], 0)}{unit} {_when(axis_labels[low[0]])}")
    return ChartData(
        kind=ChartKind.TEMPERATURE, title=title, subtitle=subtitle, summary=summary,
        x_labels=axis_labels, day_starts=days,
        series=(Series("temperature", "Temperature", values, SeriesStyle.AREA, Tone.PRIMARY),),
        axis=nice_axis(values, label=lambda t: f"{t}°"),
        tooltips=tuple(f"{p}\n{fmt.temp(h.temperature, units.temperature, with_unit=True)}"
                       for p, h in zip(prefixes, data.hourly, strict=True)),
        data_labels=tuple(labels),
    )


def feels_like_chart(data: WeatherData, units: UnitSettings = METRIC_UNITS) -> ChartData:
    title = "Feels like vs actual"
    unit = symbol(units.temperature)
    subtitle = f"{_hours_title(data)} · {unit}"
    actual = _temps(data, units, lambda h: h.temperature)
    feels = _temps(data, units, lambda h: h.feels_like)
    if not _has_data(feels):
        return _empty(ChartKind.FEELS_LIKE, title, subtitle, "No feels-like temperatures in this forecast.")
    axis_labels, prefixes, days = hour_labels(data)

    gaps = [(i, f - a, f) for i, (a, f) in enumerate(zip(actual, feels, strict=True))
            if a is not None and f is not None]
    labels: tuple[DataLabel, ...] = ()
    if not gaps:
        summary = "No air temperatures to compare with."
    else:
        index, gap, value = max(gaps, key=lambda g: abs(g[1]))
        if gap == 0:
            summary = "Feels the same as the air temperature every hour"
        else:
            word = "warmer" if gap > 0 else "colder"
            summary = f"Feels up to {fmt.number(abs(gap), 0)}° {word} than it is {_when(axis_labels[index])}"
            labels = (DataLabel(index, value, _degrees(value), above=gap > 0),)

    def tip(prefix: str, hour: HourlyForecast) -> str:
        return (f"{prefix}\nFeels like {fmt.temp(hour.feels_like, units.temperature, with_unit=True)}"
                f"\nActual {fmt.temp(hour.temperature, units.temperature, with_unit=True)}")

    return ChartData(
        kind=ChartKind.FEELS_LIKE, title=title, subtitle=subtitle, summary=summary,
        x_labels=axis_labels, day_starts=days,
        series=(
            Series("temperature", "Actual", actual, SeriesStyle.DASHED, Tone.MUTED),
            Series("feels_like", "Feels like", feels, SeriesStyle.AREA, Tone.WARM),
        ),
        axis=nice_axis((*actual, *feels), label=lambda t: f"{t}°"),
        tooltips=tuple(tip(p, h) for p, h in zip(prefixes, data.hourly, strict=True)),
        data_labels=labels,
    )


def rain_chart(data: WeatherData, units: UnitSettings = METRIC_UNITS) -> ChartData:
    title = "Chance of rain"
    subtitle = f"{_hours_title(data)} · %"
    values = _hourly(data, lambda h: _rain(h.rain_probability))
    peak = _extreme(values, True)
    if peak is None:
        return _empty(ChartKind.RAIN, title, subtitle, "No rain forecast for these hours.")
    axis_labels, prefixes, days = hour_labels(data)
    labels: tuple[DataLabel, ...] = ()
    if peak[1] > 0:
        text = fmt.percent(peak[1])
        labels = (DataLabel(peak[0], peak[1], text),)
        summary = f"Most likely {_when(axis_labels[peak[0]])}: {text}"
    else:
        summary = "0% chance of rain in every hour shown"
    return ChartData(
        kind=ChartKind.RAIN, title=title, subtitle=subtitle, summary=summary,
        x_labels=axis_labels, day_starts=days,
        series=(Series("rain", "Chance of rain", values, SeriesStyle.BAR, Tone.RAIN),),
        axis=Axis(0.0, 100.0, RAIN_TICKS, tuple(f"{int(t)}%" for t in RAIN_TICKS)),
        tooltips=tuple(f"{p}\n{fmt.percent(h.rain_probability)} chance of rain"
                       for p, h in zip(prefixes, data.hourly, strict=True)),
        data_labels=labels,
    )


def wind_chart(data: WeatherData, units: UnitSettings = METRIC_UNITS) -> ChartData:
    title = "Wind"
    unit = units.wind_speed
    subtitle = f"{_hours_title(data)} · {symbol(unit)}"
    speeds = _hourly(data, lambda h: _shown(h.wind_speed, unit))
    gusts = _hourly(data, lambda h: _shown(h.wind_gusts, unit))
    strongest = _extreme(speeds, True)
    if strongest is None:
        return _empty(ChartKind.WIND, title, subtitle, "No hourly wind speeds in this forecast.")
    axis_labels, prefixes, days = hour_labels(data)
    series = [Series("wind", "Wind", speeds, SeriesStyle.AREA, Tone.PRIMARY)]
    summary = f"Strongest {fmt.measurement(strongest[1], unit)} {_when(axis_labels[strongest[0]])}"
    top_gust = _extreme(gusts, True)
    if top_gust is not None:
        series.append(Series("gusts", "Gusts", gusts, SeriesStyle.DASHED, Tone.MUTED))
        summary += f" · gusts up to {fmt.measurement(top_gust[1], unit)}"

    def tip(prefix: str, hour: HourlyForecast) -> str:
        lines = [prefix, f"Wind {fmt.wind(hour.wind_speed, unit)}"]
        if not fmt.is_missing(hour.wind_gusts):
            lines.append(f"Gusts {fmt.wind(hour.wind_gusts, unit)}")
        return "\n".join(lines)

    return ChartData(
        kind=ChartKind.WIND, title=title, subtitle=subtitle, summary=summary,
        x_labels=axis_labels, day_starts=days, series=tuple(series),
        axis=nice_axis((*speeds, *gusts), minimum_step=1.0, from_zero=True),
        tooltips=tuple(tip(p, h) for p, h in zip(prefixes, data.hourly, strict=True)),
        data_labels=(DataLabel(strongest[0], strongest[1], fmt.number(strongest[1], 1)),),
    )


def daily_chart(data: WeatherData, units: UnitSettings = METRIC_UNITS) -> ChartData:

    title = "Highs and lows"
    unit = symbol(units.temperature)
    subtitle = f"{fmt.days_title(len(data.daily))} · {unit}"
    highs = tuple(_whole(fmt.temp_number(d.temp_max, units.temperature)) for d in data.daily)
    lows = tuple(_whole(fmt.temp_number(d.temp_min, units.temperature)) for d in data.daily)
    warm, cool = _extreme(highs, True), _extreme(lows, False)
    if warm is None and cool is None:
        return _empty(ChartKind.DAILY, title, subtitle, "No daily forecast for this place.")
    names = tuple("Today" if i == 0 else fmt.weekday(d.date) for i, d in enumerate(data.daily))
    labels = [DataLabel(i, v, _degrees(v), above=True) for i, v in enumerate(highs) if v is not None]
    labels += [DataLabel(i, v, _degrees(v), above=False) for i, v in enumerate(lows) if v is not None]
    parts = []
    if warm is not None:
        parts.append(f"Warmest: {names[warm[0]]}, {fmt.number(warm[1], 0)}{unit}")
    if cool is not None:
        parts.append(f"coolest: {names[cool[0]]}, {fmt.number(cool[1], 0)}{unit}")
    summary = " · ".join(parts)

    def tip(i: int) -> str:
        day = data.daily[i]
        heading = "Today" if i == 0 else fmt.day_and_date(day.date)
        return (f"{heading}\nHigh {fmt.temp(day.temp_max, units.temperature, with_unit=True)}"
                f"\nLow {fmt.temp(day.temp_min, units.temperature, with_unit=True)}"
                f"\nRain {fmt.percent(day.rain_probability)}")

    return ChartData(
        kind=ChartKind.DAILY, title=title, subtitle=subtitle, summary=summary[:1].upper() + summary[1:],
        x_labels=names,
        series=(
            Series("low", "Low", lows, SeriesStyle.RANGE, Tone.COOL),
            Series("high", "High", highs, SeriesStyle.RANGE, Tone.WARM),
        ),
        axis=nice_axis((*highs, *lows), label=lambda t: f"{t}°"),
        tooltips=tuple(tip(i) for i in range(len(data.daily))),
        data_labels=tuple(labels),
    )


BUILDERS: dict[ChartKind, Callable[[WeatherData, UnitSettings], ChartData]] = {
    ChartKind.TEMPERATURE: temperature_chart,
    ChartKind.FEELS_LIKE: feels_like_chart,
    ChartKind.RAIN: rain_chart,
    ChartKind.WIND: wind_chart,
    ChartKind.DAILY: daily_chart,
}


def build_charts(data: WeatherData, units: UnitSettings = METRIC_UNITS) -> dict[ChartKind, ChartData]:
    
    return {kind: BUILDERS[kind](data, units) for kind in CHART_LABELS}
