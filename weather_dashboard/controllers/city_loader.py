from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Protocol

from ..config import AUTO_RETRY_AFTER, CITY_FETCH_PARALLEL
from ..errors import UNEXPECTED_MESSAGE, ErrorKind, WeatherError
from ..models import CityWeather, LoadStatus, Place, WeatherData

log = logging.getLogger(__name__)


class CitySource(Protocol):

    def peek(self, place: Place) -> WeatherData | None: ...

    def get(self, place: Place, force: bool = False) -> WeatherData: ...

    def remember(self, data: WeatherData) -> WeatherData: ...


class CityWeatherLoader:
    def __init__(
        self,
        source: CitySource,
        on_change: Callable[[], None] | None = None,
        max_parallel: int = CITY_FETCH_PARALLEL,
        retry_after: timedelta = AUTO_RETRY_AFTER,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self._source = source
        self._retry_after = retry_after
        self._clock = clock
        self._failed_at: dict[str, datetime] = {} 
        self._on_change = on_change or (lambda: None)
        self._limit = asyncio.Semaphore(max_parallel)
        self._entries: dict[str, CityWeather] = {}
        self._generation: dict[str, int] = {} 

    def entry(self, place: Place) -> CityWeather:
    
        return self._entries.get(place.key) or CityWeather(place)

    def entries(self, places: Iterable[Place]) -> tuple[CityWeather, ...]:
        return tuple(self.entry(p) for p in places)

    def _put(self, entry: CityWeather) -> None:
        self._entries[entry.place.key] = entry
        self._on_change()

    async def load(self, places: Iterable[Place], force: bool = False) -> None:

        places = tuple(places)
        if places:
            await asyncio.gather(*(self._load_one(p, force) for p in places))

    async def _load_one(self, place: Place, force: bool) -> None:
        if not force:
            cached = self._source.peek(place)
            if cached is not None:
                if self.entry(place).data is not cached or self.entry(place).status is not LoadStatus.READY:
                    self._put(CityWeather(place, LoadStatus.READY, cached))
                return
            failed_at = self._failed_at.get(place.key)
            if failed_at is not None and self._clock() - failed_at < self._retry_after:
                return 
        generation = self._generation.get(place.key, 0) + 1
        self._generation[place.key] = generation
        previous = self.entry(place)

        self._put(replace(previous, place=place, status=LoadStatus.LOADING, error=None))
        try:
            async with self._limit:
                data = await asyncio.to_thread(self._source.get, place, force)
        except WeatherError as err:
            outcome = replace(previous, place=place, status=LoadStatus.ERROR, error=err)
            self._failed_at[place.key] = self._clock()
        except Exception:
            log.exception("unexpected error loading %s", place.label)
            error = WeatherError(UNEXPECTED_MESSAGE, ErrorKind.DATA)
            outcome = replace(previous, place=place, status=LoadStatus.ERROR, error=error)
            self._failed_at[place.key] = self._clock()
        else:
            outcome = CityWeather(place, LoadStatus.READY, data)
            self._failed_at.pop(place.key, None)
        if self._generation.get(place.key) == generation: 
            self._put(outcome)

    def adopt(self, data: WeatherData) -> None:

        self._source.remember(data)
        key = data.place.key
        current = self._entries.get(key)
        if current is not None and current.data is data and current.status is LoadStatus.READY:
            return
        self._generation[key] = self._generation.get(key, 0) + 1
        self._failed_at.pop(key, None)
        self._put(CityWeather(data.place, LoadStatus.READY, data))

    def forget(self, keep: Iterable[Place]) -> None:

        wanted = {p.key for p in keep}
        for key in [k for k in self._entries if k not in wanted]:
            del self._entries[key]
            self._generation.pop(key, None)
            self._failed_at.pop(key, None)
