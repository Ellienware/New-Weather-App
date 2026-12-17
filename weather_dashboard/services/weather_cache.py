from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from ..config import CITY_CACHE_SIZE, CITY_CACHE_TTL
from ..models import Place, WeatherData

FetchPlace = Callable[[Place], WeatherData]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WeatherCache:
    def __init__(
        self,
        fetch_place: FetchPlace,
        ttl: timedelta = CITY_CACHE_TTL,
        max_entries: int = CITY_CACHE_SIZE,
        clock: Callable[[], datetime] = _utc_now,
    ):
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1")
        self._fetch_place = fetch_place
        self.ttl = ttl
        self.max_entries = max_entries
        self._clock = clock
   
        self._entries: OrderedDict[str, tuple[datetime, int, WeatherData]] = OrderedDict()
        self._stores = 0
        self._lock = threading.Lock() 
        self._fetch_locks: dict[str, threading.Lock] = {}

    def peek(self, place: Place) -> WeatherData | None:
   
        with self._lock:
            entry = self._entries.get(place.key)
        if entry is None or self._clock() - entry[0] >= self.ttl:
            return None
        return entry[2]

    def remember(self, data: WeatherData) -> WeatherData:
    
        key = data.place.key
        with self._lock:
            self._entries.pop(key, None)
            self._stores += 1
            self._entries[key] = (self._clock(), self._stores, data)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False) 
        return data

    def forget(self, place: Place | None = None) -> None:
        
        with self._lock:
            if place is None:
                self._entries.clear()
            else:
                self._entries.pop(place.key, None)

    def get(self, place: Place, force: bool = False) -> WeatherData:
 
        if not force:
            cached = self.peek(place)
            if cached is not None:
                return cached
        with self._lock:
            stores_before = self._stores
        with self._fetch_lock(place.key):
          
            with self._lock:
                entry = self._entries.get(place.key)
            if entry is not None and entry[1] > stores_before:
                return entry[2]
            if not force:
                cached = self.peek(place)
                if cached is not None:
                    return cached
            return self.remember(self._fetch_place(place))

    def _fetch_lock(self, key: str) -> threading.Lock:
        with self._lock:
            return self._fetch_locks.setdefault(key, threading.Lock())
