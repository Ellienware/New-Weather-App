from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from typing import Any

from ..config import GEOCODE_URL, PLACE_CACHE_SIZE, SUGGESTION_COUNT, SUGGESTION_MIN_CHARS
from ..errors import EMPTY_CITY_MESSAGE, ErrorKind, WeatherError
from ..models import Place
from .http_client import HttpClient, translate_errors
from .parsers import parse_place

log = logging.getLogger(__name__)


def validate_city(city: str | None) -> str:
  
    city = (city or "").strip()
    if not city:
        raise WeatherError(EMPTY_CITY_MESSAGE, ErrorKind.INPUT)
    return city


class GeocodingService:


    def __init__(self, client: HttpClient, cache_size: int = PLACE_CACHE_SIZE):
        self._client = client
        self._cache_size = cache_size
        self._cache: OrderedDict[str, Place] = OrderedDict()
        self._lock = threading.Lock()

    # ---- Cache ------------------------------------------------------------------
    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _cached(self, key: str) -> Place | None:
        with self._lock:
            return self._cache.get(key)

    def _remember(self, key: str, place: Place) -> None:
        with self._lock:
            if key not in self._cache and len(self._cache) >= self._cache_size:
                self._cache.popitem(last=False) 
            self._cache[key] = place

    # ---- Lookups --------------------------------------------------------------------
    def _results(self, query: str, count: int) -> list[dict[str, Any]]:
        data = self._client.get_json(GEOCODE_URL, {"name": query, "count": count, "language": "en"})
        results = data.get("results") or []
        log.debug("geocoding results for %r: %s", query, results)
        return results

    def geocode(self, city: str) -> Place:

        city = validate_city(city)
        key = city.casefold()
        cached = self._cached(key)
        if cached is not None:
            return cached
        with translate_errors():
            results = self._results(city, 1)
            if not results:
                raise WeatherError(f"Couldn't find a city called “{city}”.", ErrorKind.NOT_FOUND)
            place = parse_place(results[0])
        self._remember(key, place)
        return place

    def search(self, query: str | None, count: int = SUGGESTION_COUNT) -> tuple[Place, ...]:

        query = (query or "").strip()
        if len(query) < SUGGESTION_MIN_CHARS:
            return ()
        with translate_errors():
            places: list[Place] = []
            for result in self._results(query, count):
                try:
                    place = parse_place(result)
                except (KeyError, TypeError, ValueError, AttributeError):
                    log.debug("skipping malformed geocoding result: %r", result)
                    continue
                if all(p.key != place.key for p in places): 
                    places.append(place)
            return tuple(places)
