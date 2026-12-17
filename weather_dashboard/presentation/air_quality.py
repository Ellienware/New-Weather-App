from __future__ import annotations

from dataclasses import dataclass

from ..models import AirQuality
from ..utils import formatter as fmt
from ..utils.formatter import DASH

STANDARD = "US AQI"
STANDARD_NAME = "US EPA Air Quality Index"
STANDARD_NOTE = (
    "US EPA Air Quality Index, 0–500 (higher is worse), computed by Open-Meteo from the "
    "Copernicus (CAMS) air-quality forecast. It is the highest of the pollutants' own indices."
)
UNIT_NOTE = (
    "Concentrations are in µg/m³: micrograms of the pollutant in a cubic metre of air near "
    "the ground. Pollen is counted in grains per cubic metre."
)
DISCLAIMER = (
    "General guidance based on the US EPA's AQI categories, not medical advice. "
    "Follow your local health authority's advice."
)
SENSITIVE = "people more sensitive to air pollution, such as those with heart or lung conditions, " \
            "older adults and children"


CATEGORIES: tuple[tuple[str, int, int], ...] = (
    ("Good", 0, 50),
    ("Moderate", 51, 100),
    ("Unhealthy for sensitive groups", 101, 150),
    ("Unhealthy", 151, 200),
    ("Very unhealthy", 201, 300),
    ("Hazardous", 301, 500),
)


GUIDANCE: dict[str, tuple[str, str]] = {
    "Good": ("Air quality is satisfactory, with little or no risk from pollution.",
             "A good time to be active outside."),
    "Moderate": ("Air quality is acceptable, though unusually sensitive people may be affected.",
                 "If you are unusually sensitive, consider shorter or lighter outdoor activity."),
    "Unhealthy for sensitive groups": (
        f"Sensitive groups ({SENSITIVE}) may feel effects; most others are less likely to.",
        "If you are in a sensitive group, consider reducing long or intense activity outdoors."),
    "Unhealthy": ("Some people in the general public may feel effects; sensitive groups may feel more.",
                  "Consider reducing long or intense outdoor activity; sensitive groups may prefer to stay "
                  "indoors."),
    "Very unhealthy": ("Health alert: everyone is more likely to be affected.",
                       "Consider avoiding long or intense outdoor activity and keeping windows closed."),
    "Hazardous": ("Health warning of emergency conditions: everyone is more likely to be affected.",
                  "Consider staying indoors with windows closed, and follow local authority advice."),
}


@dataclass(frozen=True)
class PollutantInfo:
    key: str
    label: str
    name: str
    about: str 
    averaging: str 


POLLUTANTS: tuple[PollutantInfo, ...] = (
    PollutantInfo("pm2_5", "PM2.5", "Fine particles",
                  "Particles 2.5 micrometres across or smaller, e.g. from smoke, traffic and industry.",
                  "24-hour average"),
    PollutantInfo("pm10", "PM10", "Coarse particles",
                  "Particles up to 10 micrometres across, e.g. dust and construction.", "24-hour average"),
    PollutantInfo("ozone", "O3", "Ozone",
                  "Ground-level ozone forms when sunlight reacts with exhaust and industrial emissions; "
                  "it is usually highest on sunny afternoons.", "higher of 1-hour and 8-hour values"),
    PollutantInfo("nitrogen_dioxide", "NO2", "Nitrogen dioxide",
                  "A gas mostly from vehicle exhaust and burning fuel.", "1-hour value"),
    PollutantInfo("carbon_monoxide", "CO", "Carbon monoxide",
                  "A colourless gas from fuel that doesn't burn completely, e.g. traffic.", "8-hour average"),
    PollutantInfo("sulphur_dioxide", "SO2", "Sulphur dioxide",
                  "A gas mostly from burning coal and oil, and from volcanoes.",
                  "higher of 1-hour and 24-hour values"),
)
POLLEN_NAMES = {"grass": "Grass", "birch": "Birch", "alder": "Alder", "mugwort": "Mugwort",
                "olive": "Olive", "ragweed": "Ragweed"}
POLLEN_UNAVAILABLE = ("Pollen forecasts (CAMS) cover Europe only, in the pollen season, "
                      "so there are none for this place right now.")
CONCENTRATION_UNIT = "µg/m³"
POLLEN_UNIT = "grains/m³"


@dataclass(frozen=True)
class PollutantView:
    key: str
    label: str
    name: str 
    value: str
    unit: str
    index: str
    category: str
    about: str
    available: bool


@dataclass(frozen=True)
class PollenView:
    name: str
    value: str


@dataclass(frozen=True)
class AirQualityView:
    available: bool
    aqi: str
    category: str
    standard: str 
    standard_note: str
    scale_position: float | None
    summary: str
    advice: str
    disclaimer: str
    main_pollutant: str
    pollutants: tuple[PollutantView, ...]
    pollen: tuple[PollenView, ...]
    pollen_note: str
    outlook: str
    updated: str
    unit_note: str = UNIT_NOTE
    missing_note: str = ""


# ---- Rules (pure, tested) ----------------------------------------------------------------------
def category(aqi: float | None) -> str:

    return fmt.aqi_level(aqi)


def scale_position(aqi: float | None) -> float | None:

    if aqi is None or fmt.is_missing(aqi):
        return None
    value = max(0.0, float(aqi))
    rounded = fmt.round_half_up(value)
    index = next((i for i, (_, _, high) in enumerate(CATEGORIES) if rounded <= high), len(CATEGORIES) - 1)
    start = CATEGORIES[index - 1][2] if index else 0
    high = CATEGORIES[index][2]
    share = min(1.0, max(0.0, (value - start) / (high - start)))
    return round((index + share) / len(CATEGORIES), 4)


def concentration(value: float | None) -> str:

    if value is None or fmt.is_missing(value):
        return DASH
    if value >= 100:
        return f"{fmt.round_half_up(value):,}"
    return fmt.number(value, 1)


def main_pollutant(air: AirQuality) -> PollutantInfo | None:

    scored = [(getattr(air, f"us_aqi_{p.key}"), -i, p) for i, p in enumerate(POLLUTANTS)]
    scored = [s for s in scored if s[0] is not None]
    return max(scored, key=lambda s: (s[0], s[1]))[2] if scored else None


def outlook(air: AirQuality) -> str:

    known = [(value, time) for time, value in air.outlook if value is not None]
    if not known:
        return ""
    worst = max(known, key=lambda item: item[0])
    return (f"Highest in the next {len(air.outlook)} hours: {fmt.whole(worst[0])} "
            f"({category(worst[0])}) at {fmt.clock(worst[1])}")


def _pollutant(air: AirQuality, info: PollutantInfo) -> PollutantView:
    value = getattr(air, info.key)
    index = getattr(air, f"us_aqi_{info.key}")
    about = (f"{info.name} ({info.label}). {info.about} Measured in {CONCENTRATION_UNIT} "
             f"(micrograms per cubic metre). Its US AQI uses the {info.averaging}.")
    return PollutantView(
        key=info.key, label=info.label, name=info.name, value=concentration(value), unit=CONCENTRATION_UNIT,
        index=fmt.whole(index), category=category(index), about=about,
        available=not fmt.is_missing(value) or not fmt.is_missing(index),
    )


def build_air_quality_view(air: AirQuality | None) -> AirQualityView:
    pollutants = tuple(_pollutant(air, info) for info in POLLUTANTS) if air else ()
    available = air is not None and (not fmt.is_missing(air.us_aqi) or any(p.available for p in pollutants))
    if air is None or not available:
        return AirQualityView(
            available=False, aqi=DASH, category=DASH, standard=STANDARD, standard_note=STANDARD_NOTE,
            scale_position=None, summary="", advice="", disclaimer=DISCLAIMER, main_pollutant="",
            pollutants=pollutants, pollen=(), pollen_note=POLLEN_UNAVAILABLE, outlook="", updated="",
            missing_note="No air-quality readings are available for this place right now.",
        )
    level = category(air.us_aqi)
    summary, advice = GUIDANCE.get(level, ("The overall index isn't available right now.", ""))
    main = main_pollutant(air)
    missing = [p.label for p in pollutants if not p.available]
    pollen = tuple(PollenView(POLLEN_NAMES.get(r.kind, r.kind.title()),
                              f"{fmt.round_half_up(r.grains or 0):,} {POLLEN_UNIT}")
                   for r in air.pollen)
    return AirQualityView(
        available=True,
        aqi=fmt.whole(air.us_aqi),
        category=level,
        standard=STANDARD,
        standard_note=STANDARD_NOTE,
        scale_position=scale_position(air.us_aqi),
        summary=summary,
        advice=advice,
        disclaimer=DISCLAIMER,
        main_pollutant=f"{main.name} ({main.label})" if main and level != DASH else "",
        pollutants=pollutants,
        pollen=pollen,
        pollen_note="" if pollen else POLLEN_UNAVAILABLE,
        outlook=outlook(air),
        updated=f"Reading for {fmt.clock(air.time)}, local time" if air.time else "",
        missing_note=f"Not available here: {', '.join(missing)}." if missing else "",
    )
