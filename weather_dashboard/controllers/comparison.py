from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable

from ..config import COMPARE_MAX, COMPARE_MIN
from ..errors import UNEXPECTED_MESSAGE, WeatherError
from ..models import CityWeather, Place
from ..services.geocoding_service import validate_city
from . import favorites as place_list
from .city_loader import CityWeatherLoader

log = logging.getLogger(__name__)

Geocode = Callable[[str], Place]
FULL_MESSAGE = f"You can compare up to {COMPARE_MAX} cities. Remove one first."


class ComparisonController:
    def __init__(
        self,
        loader: CityWeatherLoader,
        geocode: Geocode | None,
        on_change: Callable[[], None] | None = None,
    ):
        self._loader = loader
        self._geocode = geocode
        self._on_change = on_change or (lambda: None)
        self.selected: tuple[Place, ...] = ()
        self.message: str | None = None  
        self.adding = False

    # ---- State -----------------------------------------------------------------
    @property
    def ready(self) -> bool:
       
        return len(self.selected) >= COMPARE_MIN

    @property
    def full(self) -> bool:
        return len(self.selected) >= COMPARE_MAX

    def is_selected(self, place: Place) -> bool:
        return place_list.contains(self.selected, place)

    def entries(self) -> tuple[CityWeather, ...]:
        return self._loader.entries(self.selected)

    def _changed(self) -> None:
        self._on_change()

    # ---- Selection -----------------------------------------------------------------
    async def start(self, suggested: Iterable[Place]) -> None:

        if not self.selected:
            self.selected = place_list.unique(suggested)[:COMPARE_MAX]
        self.message = None
        self._changed()
        await self._loader.load(self.selected)

    async def toggle(self, place: Place) -> None:
        if self.is_selected(place):
            self.remove(place)
            return
        await self.select(place)

    async def select(self, place: Place) -> None:
        if self.is_selected(place):
            return
        if self.full:
            self.message = FULL_MESSAGE
            self._changed()
            return
        self.selected = self.selected + (place,)
        self.message = None
        self._changed()
        await self._loader.load([place])

    def remove(self, place: Place) -> None:
        self.selected = place_list.remove(self.selected, place)
        self.message = None
        self._changed()

    async def add_city(self, name: str | None) -> None:

        if self._geocode is None:
            self.message = "Searching for other cities isn't available."
            self._changed()
            return
        try:
            name = validate_city(name)
        except WeatherError as err:
            self.message = str(err)
            self._changed()
            return
        self.adding, self.message = True, None
        self._changed()
        try:
            place = await asyncio.to_thread(self._geocode, name)
        except WeatherError as err:
            self.message = str(err)
        except Exception:
            log.exception("unexpected error looking up %r", name)
            self.message = UNEXPECTED_MESSAGE
        else:
            self.adding = False
            if self.is_selected(place):
                self.message = f"{place.label} is already in the comparison."
                self._changed()
                return
            await self.select(place)
            return
        self.adding = False
        self._changed()

    async def refresh(self) -> None:

        await self._loader.load(self.selected, force=True)

    async def retry(self, place: Place) -> None:
        await self._loader.load([place], force=True)
