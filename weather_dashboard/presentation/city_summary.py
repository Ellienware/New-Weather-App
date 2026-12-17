from __future__ import annotations

from dataclasses import dataclass

from ..models import CityWeather, LoadStatus
from ..utils import formatter as fmt
from ..utils.formatter import DASH
from ..utils.unit_converter import METRIC_UNITS, UnitSettings
from ..utils.weather_codes import UNKNOWN, describe


@dataclass(frozen=True)
class CitySummaryView:
    key: str  
    name: str
    region: str
    temp: str 
    icon: str
    description: str
    high_low: str 
    status: str 
    loading: bool = False
    failed: bool = False 
    error: str = "" 
    retryable: bool = False


def build_city_summary(entry: CityWeather, units: UnitSettings = METRIC_UNITS) -> CitySummaryView:
    place, data = entry.place, entry.data
    failed = entry.status is LoadStatus.ERROR
    if data is None:
        status = "Loading…" if entry.is_loading or entry.status is LoadStatus.IDLE else "Couldn't load"
        description, icon = "", UNKNOWN[1] 
        temp, high_low = DASH, ""
    else:
        cur = data.current
        description, icon = describe(cur.weather_code, cur.is_day)
        temp = fmt.temp(cur.temperature, units.temperature, with_unit=True)
        today = data.daily[0] if data.daily else None
        high_low = ""
        if today is not None and (today.temp_max is not None or today.temp_min is not None):
            high = fmt.temp(today.temp_max, units.temperature)
            low = fmt.temp(today.temp_min, units.temperature)
            high_low = f"H {high} · L {low}"
        status = "Updating…" if entry.is_loading else ("Showing earlier data" if failed else "")
    return CitySummaryView(
        key=place.key,
        name=place.name,
        region=place.region,
        temp=temp,
        icon=icon,
        description=description,
        high_low=high_low,
        status=status,
        loading=entry.is_loading,
        failed=failed,
        error=str(entry.error) if entry.error else "",
        retryable=bool(entry.error and entry.error.retryable),
    )
