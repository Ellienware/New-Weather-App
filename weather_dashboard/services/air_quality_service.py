from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable

from ..config import AIR_QUALITY_CACHE_SECONDS, AIR_QUALITY_CACHE_SIZE, AIR_QUALITY_URL
from ..models import AirQuality, Place
from .http_client import HttpClient, translate_errors
from .parsers import POLLEN_KINDS, POLLUTANTS, parse_air_quality

log = logging.getLogger(__name__)

AIR_VARS = ",".join([
    "us_aqi",
    *POLLUTANTS,
    *(f"us_aqi_{name}" for name in POLLUTANTS),
    *(f"{kind}_pollen" for kind in POLLEN_KINDS),
])
OUTLOOK_VARS = "us_aqi"


class AirQualityService:

    def __init__(self, client: HttpClient, ttl: float = AIR_QUALITY_CACHE_SECONDS,
                 max_entries: int = AIR_QUALITY_CACHE_SIZE, clock: Callable[[], float] = time.monotonic):
        self._client = client
        self.ttl = ttl
        self._max = max_entries
        self._clock = clock
        self._cache: OrderedDict[str, tuple[float, AirQuality]] = OrderedDict()
        self._lock = threading.Lock()
        self.requests = 0 

    def cached(self, place: Place) -> AirQuality | None:
        with self._lock:
            entry = self._cache.get(place.key)
            if entry is None or self._clock() - entry[0] >= self.ttl:
                return None
            self._cache.move_to_end(place.key)
            return entry[1]

    def _remember(self, place: Place, air: AirQuality) -> None:
        with self._lock:
            self._cache[place.key] = (self._clock(), air)
            self._cache.move_to_end(place.key)
            while len(self._cache) > self._max:
                self._cache.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def fetch(self, place: Place, force: bool = False) -> AirQuality:
        if not force:
            cached = self.cached(place)
            if cached is not None:
                return cached
        with translate_errors():
            self.requests += 1
            data = self._client.get_json(
                AIR_QUALITY_URL,
                {
                    "latitude": place.latitude,
                    "longitude": place.longitude,
                    "current": AIR_VARS,
                    "hourly": OUTLOOK_VARS,
                    "forecast_days": 2,
                    "timezone": "auto",
                },
            )
            log.debug("air quality response: %s", data)
            air = parse_air_quality(data)
        self._remember(place, air)
        return air
