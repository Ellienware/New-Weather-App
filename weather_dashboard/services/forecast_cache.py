from __future__ import annotations

import json
import logging
from dataclasses import fields, replace
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import CACHE_CLOCK_SKEW, CACHE_MAX_AGE
from ..models import AirQuality, Place, PollenReading, WeatherData
from .parsers import parse_weather_data

log = logging.getLogger(__name__)

FORMAT_VERSION = 1


def encode(data: WeatherData) -> str | None:

    if data.raw is None or data.fetched_at is None:
        return None
    air = data.air_quality
    return json.dumps(
        {
            "v": FORMAT_VERSION,
            "place": data.place.to_dict(),
            "fetched_at": data.fetched_at.astimezone(timezone.utc).isoformat(),
            "data": data.raw,
            "air": None if air is None else air_to_dict(air),
        },
        separators=(",", ":"),
    )


def _local_iso(now_utc: datetime, offset_seconds: int) -> str:
 
    local = now_utc.astimezone(timezone(timedelta(seconds=offset_seconds)))
    return local.strftime("%Y-%m-%dT%H:%M")


def _number(value: Any) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


AIR_NUMBERS = tuple(f.name for f in fields(AirQuality) if f.name not in ("pollen", "outlook", "time"))


def air_to_dict(air: AirQuality) -> dict[str, Any]:
    out: dict[str, Any] = {name: getattr(air, name) for name in AIR_NUMBERS}
    out["pollen"] = [[p.kind, p.grains] for p in air.pollen]
    out["outlook"] = [list(item) for item in air.outlook]
    out["time"] = air.time
    return out


def _air_quality(saved: Any) -> AirQuality | None:

    if not isinstance(saved, dict):
        return None
    pollen = tuple(
        PollenReading(item[0], grains)
        for item in saved.get("pollen") or []
        if isinstance(item, list) and len(item) == 2 and isinstance(item[0], str)
        and (grains := _number(item[1])) is not None
    )
    outlook = tuple(
        (item[0], _number(item[1]))
        for item in saved.get("outlook") or []
        if isinstance(item, list) and len(item) == 2 and isinstance(item[0], str)
    )
    time = saved.get("time") if isinstance(saved.get("time"), str) else None
    return AirQuality(**{name: _number(saved.get(name)) for name in AIR_NUMBERS},
                      pollen=pollen, outlook=outlook, time=time)


def decode(text: Any, now_utc: datetime) -> WeatherData | None:

    if not isinstance(text, str) or not text:
        return None
    try:
        record = json.loads(text)
        if not isinstance(record, dict) or record.get("v") != FORMAT_VERSION:
            return None
        place = Place.from_dict(record.get("place"))
        raw = record.get("data")
        fetched_at = datetime.fromisoformat(record["fetched_at"])
        if place is None or not isinstance(raw, dict) or fetched_at.tzinfo is None:
            return None
        age = now_utc - fetched_at
        if age > CACHE_MAX_AGE or age < -CACHE_CLOCK_SKEW:
            log.debug("saved forecast ignored (age %s)", age)
            return None
        now_local = _local_iso(now_utc, int(raw.get("utc_offset_seconds") or 0))
        data = parse_weather_data(place, raw, fetched_at=fetched_at, now_local=now_local)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as err:
        log.debug("saved forecast unreadable: %r", err)
        return None
    air = _air_quality(record.get("air"))
    return data if air is None else replace(data, air_quality=air)
