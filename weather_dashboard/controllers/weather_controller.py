from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any

from ..config import (
    AUTO_REFRESH_AFTER,
    AUTO_RETRY_AFTER,
    CURRENT_LOCATION_NAME,
    DEFAULT_CITY,
    FAVORITES_MAX,
    PREF_CITY,
    PREF_FAVORITES,
    PREF_LAST_FORECAST,
    PREF_LEGACY_UNITS,
    PREF_LOCATION_CONSENT,
    PREF_LOCATION_ENABLED,
    PREF_PLACE,
    PREF_RECENTS,
    PREF_UNIT_SETTINGS,
    RECENTS_MAX,
    SUGGESTION_MIN_CHARS,
)
from ..errors import UNEXPECTED_MESSAGE, ErrorKind, WeatherError, location_error
from ..models import AirQuality, Coordinates, LoadStatus, Place, WeatherData
from ..services import forecast_cache
from ..services.geocoding_service import validate_city
from ..services.preferences import MemoryPreferences, Preferences
from ..utils.unit_converter import METRIC_UNITS, UnitSettings
from . import favorites as favs

log = logging.getLogger(__name__)


IDLE, LOADING, READY, ERROR = LoadStatus.IDLE, LoadStatus.LOADING, LoadStatus.READY, LoadStatus.ERROR


Target = str | Place
FetchWeather = Callable[[Target], WeatherData]
FetchAirQuality = Callable[[Place], AirQuality]
SearchPlaces = Callable[[str], tuple[Place, ...]]
Locate = Callable[[], Awaitable[Coordinates]] 
NamePlace = Callable[[Coordinates], Place]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class AppState:
    status: LoadStatus = IDLE
    forecast: WeatherData | None = None
    error: WeatherError | None = None
    units: UnitSettings = METRIC_UNITS
    city: str = DEFAULT_CITY
    suggestions: tuple[Place, ...] = ()
    favorites: tuple[Place, ...] = ()
    recents: tuple[Place, ...] = ()
    from_cache: bool = False
    locating: bool = False
    on_device_location: bool = False
    location_enabled: bool = True
    location_consent: bool = False
 
    air_status: LoadStatus = IDLE

    def is_favorite(self, place: Place | None) -> bool:
        return favs.contains(self.favorites, place)

    @property
    def favorites_full(self) -> bool:
        return len(self.favorites) >= FAVORITES_MAX


def _key(target: Target) -> str:
    if isinstance(target, Place):
        return "@" + target.key
    return target.strip().casefold()


def _name(target: Target) -> str:
    return target.name if isinstance(target, Place) else target


class WeatherController:
    def __init__(
        self,
        fetch: FetchWeather,
        on_change: Callable[[AppState], None] | None = None,
        prefs: Preferences | None = None,
        default_city: str = DEFAULT_CITY,
        fetch_air: FetchAirQuality | None = None,
        search_places: SearchPlaces | None = None,
        clock: Callable[[], datetime] = _utc_now,
        locate: Locate | None = None,
        name_place: NamePlace | None = None,
    ):
        self._clock = clock
        self._data_time: datetime | None = None
        self._last_attempt: datetime | None = None
        self._fetch = fetch
        self._fetch_air = fetch_air
        self._search_places = search_places
        self._locate = locate
        self._name_place = name_place
        self._device_key: str | None = None
        self._on_change = on_change or (lambda state: None)
        self._prefs = prefs or MemoryPreferences()
        self.state = AppState(city=default_city)
        self._requested: Target = default_city
        self._shown_target: Target | None = None
        self._request_id = 0
        self._suggest_id = 0

    def _set(self, **changes: Any) -> None:
        self.state = replace(self.state, **changes)
        self._on_change(self.state)

    # ---- Preferences ------------------------------------------------------
    async def _get_places(self, key: str) -> tuple[Place, ...]:

        raw = await self._prefs.get(key)
        try:
            items = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            log.debug("ignoring unreadable %s: %r", key, raw)
            return ()
        if not isinstance(items, list):
            return ()
        return favs.unique(p for p in map(Place.from_dict, items) if p is not None)

    async def _put_places(self, key: str, places: tuple[Place, ...]) -> None:
        await self._prefs.set(key, json.dumps([p.to_dict() for p in places]))

    async def restore(self) -> str:

        units = await self._restore_units()
        city = await self._prefs.get(PREF_CITY, self.state.city)
        city = city.strip() if isinstance(city, str) and city.strip() else self.state.city
        favorites = (await self._get_places(PREF_FAVORITES))[:FAVORITES_MAX]
        recents = (await self._get_places(PREF_RECENTS))[:RECENTS_MAX]

        saved = await self._get_places(PREF_PLACE)
        place = saved[0] if saved and saved[0].name.casefold() == city.casefold() else None
        enabled = await self._prefs.get(PREF_LOCATION_ENABLED, True)
        consent = await self._prefs.get(PREF_LOCATION_CONSENT, False)
        self.state = replace(
            self.state, units=units, city=city, favorites=favorites, recents=recents,
            location_enabled=enabled is not False, location_consent=consent is True,
        )
        self._requested = place or city
        await self._restore_cached_forecast(place, city)
        return city

    async def _restore_cached_forecast(self, place: Place | None, city: str) -> None:

        cached = forecast_cache.decode(await self._prefs.get(PREF_LAST_FORECAST), self._clock())
        if cached is None:
            return
        same = (cached.place.key == place.key) if place else cached.place.name.casefold() == city.casefold()
        if not same:
            return
        self.state = replace(self.state, forecast=cached, from_cache=True,
                             air_status=READY if cached.air_quality else IDLE)
        self._shown_target = self._requested 
        self._data_time = cached.fetched_at

    async def _save_forecast(self, forecast: WeatherData) -> None:
        text = forecast_cache.encode(forecast)
        if text is not None:
            await self._prefs.set(PREF_LAST_FORECAST, text)

    # ---- Auto refresh -------------------------------------------------------
    async def auto_refresh(self) -> bool:

        state, now = self.state, self._clock()
        if state.status == LOADING:
            return False
        if state.status == ERROR:

            if state.error is None or not state.error.auto_retryable or self._last_attempt is None:
                return False
            if now - self._last_attempt < AUTO_RETRY_AFTER:
                return False
            await self.retry()
            return True
        if state.forecast is None or self._data_time is None:
            return False
        if now - self._data_time < AUTO_REFRESH_AFTER:
            return False
        await self.refresh()
        return True

    async def load_initial(self) -> None:
 
        await self._load(self._requested)

    # ---- Units ---------------------------------------------------------------------
    async def _restore_units(self) -> UnitSettings:

        saved = await self._prefs.get(PREF_UNIT_SETTINGS)
        if isinstance(saved, str):
            try:
                return UnitSettings.from_dict(json.loads(saved))
            except ValueError:
                log.debug("ignoring unreadable unit settings: %r", saved)
        elif isinstance(saved, dict):
            return UnitSettings.from_dict(saved)
        return UnitSettings.from_legacy(await self._prefs.get(PREF_LEGACY_UNITS))

    async def set_units(self, units: UnitSettings) -> None:

        if not isinstance(units, UnitSettings):
            raise TypeError(f"expected UnitSettings, got {type(units).__name__}")
        if units == self.state.units:
            return
        self._set(units=units)
        await self._prefs.set(PREF_UNIT_SETTINGS, json.dumps(units.to_dict()))

    async def change_unit(self, measurement: str, unit: str) -> None:

        if measurement not in UnitSettings.__dataclass_fields__:
            raise ValueError(f"unknown measurement: {measurement!r}")
        await self.set_units(replace(self.state.units, **{measurement: unit}))

    # ---- Favourites ---------------------------------------------------------
    def _current_place(self) -> Place | None:
        return self.state.forecast.place if self.state.forecast else None

    async def _save_favorites(self, favorites: favs.Favorites) -> None:
        if favorites != self.state.favorites:
            self._set(favorites=favorites)
            await self._put_places(PREF_FAVORITES, favorites)

    async def toggle_favorite(self, place: Place | None = None) -> bool:

        place = place or self._current_place()
        if place is None:
            return False
        if self.state.is_favorite(place):
            await self.remove_favorite(place)
            return False
        return await self.add_favorite(place)

    async def add_favorite(self, place: Place | None = None) -> bool:

        place = place or self._current_place()
        if place is None:
            return False
        await self._save_favorites(favs.add(self.state.favorites, place))
        return self.state.is_favorite(place)

    async def remove_favorite(self, place: Place) -> None:
        await self._save_favorites(favs.remove(self.state.favorites, place))

    async def move_favorite(self, old_index: int, new_index: int) -> None:
   
        await self._save_favorites(favs.move(self.state.favorites, old_index, new_index))

    async def move_favorite_by(self, place: Place, step: int) -> None:

        await self._save_favorites(favs.move_by(self.state.favorites, place, step))

    async def forget_recent(self, place: Place) -> None:
        recents = favs.remove(self.state.recents, place)
        if recents != self.state.recents:
            self._set(recents=recents)
            await self._put_places(PREF_RECENTS, recents)

    # ---- Suggestions --------------------------------------------------------
    async def suggest(self, query: str) -> None:

        self._suggest_id += 1
        suggest_id = self._suggest_id
        query = (query or "").strip()
        if self._search_places is None or len(query) < SUGGESTION_MIN_CHARS:
            self.clear_suggestions()
            return
        try:
            places = await asyncio.to_thread(self._search_places, query)
        except Exception as err:
            log.info("suggestions unavailable for %r: %s", query, err)
            places = ()
        if suggest_id == self._suggest_id and places != self.state.suggestions:
            self._set(suggestions=tuple(places))

    def clear_suggestions(self) -> None:
        self._suggest_id += 1
        if self.state.suggestions:
            self._set(suggestions=())

    # ---- Loading ----------------------------------------------------------
    async def search(self, city: str) -> None:

        self.clear_suggestions()
        self._device_key = None
        try:
            city = validate_city(city)
        except WeatherError as err:
            self._set(status=ERROR, error=err)
            return
        await self._load(city)

    async def open_place(self, place: Place) -> None:

        self.clear_suggestions()
        self._device_key = None
        await self._load(place)

    async def refresh(self) -> None:

        await self._load(self._shown_target if self._shown_target is not None else self._requested)

    async def retry(self) -> None:

        error = self.state.error
        if error is not None and error.is_location:
            await self.use_current_location()
            return
        await self._load(self._requested)

    # ---- Current location -------------------------------------------------------
    @property
    def can_locate(self) -> bool:
        return self._locate is not None

    async def set_location_enabled(self, enabled: bool) -> None:

        changes: dict[str, Any] = {"location_enabled": enabled}
        if not enabled:
            changes["location_consent"] = False
        self._set(**changes)
        await self._prefs.set(PREF_LOCATION_ENABLED, enabled)
        if not enabled:
            await self._prefs.set(PREF_LOCATION_CONSENT, False)

    async def give_location_consent(self) -> None:
   
        self._set(location_consent=True)
        await self._prefs.set(PREF_LOCATION_CONSENT, True)

    async def use_current_location(self) -> None:

        if self.state.locating:
            return  
        if not self.state.location_enabled:
            self._set(status=ERROR, error=location_error(ErrorKind.LOCATION_DISABLED))
            return
        if self._locate is None:
            self._set(status=ERROR, error=location_error(ErrorKind.LOCATION_UNSUPPORTED))
            return
        self.clear_suggestions()
        self._request_id += 1
        request_id = self._request_id 
        self._last_attempt = self._clock()
        self._set(status=LOADING, error=None, locating=True)
        try:
            coordinates = await self._locate()
        except WeatherError as err:
            error = err
        except Exception:
            log.exception("unexpected error while locating")
            error = location_error(ErrorKind.LOCATION_UNAVAILABLE)
        else:
            if request_id != self._request_id:
                self._set(locating=False)
                return
            place = await self._place_for(coordinates)
            self._device_key = place.key
            self._set(locating=False)
            await self._load(place)
            return
        if request_id != self._request_id:
            self._set(locating=False)
            return
 
        self._set(status=ERROR, error=error, locating=False)

    async def _place_for(self, at: Coordinates) -> Place:

        fallback = Place(CURRENT_LOCATION_NAME, "", at.latitude, at.longitude)
        if self._name_place is None:
            return fallback
        try:
            named = await asyncio.to_thread(self._name_place, at)
        except Exception as err:
            log.info("no place name for the current location: %s", err)
            return fallback

        return replace(named, latitude=at.latitude, longitude=at.longitude)

    def _is_device_place(self, target: Target) -> bool:
        return isinstance(target, Place) and target.key == self._device_key

    async def _load(self, target: Target) -> None:
        if self.state.status == LOADING and _key(target) == _key(self._requested):

            return
        self._request_id += 1
        request_id = self._request_id
        self._requested = target
        self._last_attempt = self._clock()
        self._set(status=LOADING, error=None)
        try:
            forecast = await asyncio.to_thread(self._fetch, target)
        except WeatherError as err:
            error = err
        except Exception:
            log.exception("unexpected error while loading %r", target)
            error = WeatherError(UNEXPECTED_MESSAGE, ErrorKind.DATA)
        else:
            if request_id != self._request_id:
                return 
            previous = self.state.forecast
            if previous is not None and previous.place.key == forecast.place.key and previous.air_quality:

                forecast = replace(forecast, air_quality=previous.air_quality)
            self._shown_target = target
            self._data_time = forecast.fetched_at or self._clock()
            place = forecast.place
            device = self._is_device_place(target)
            if device:
                self._set(status=READY, forecast=forecast, error=None, city=_name(target),
                          from_cache=False, on_device_location=True, air_status=self._air_pending(forecast))
                await self._load_air_quality(request_id, forecast, save=False)
                return
            recents = ((place,) + favs.remove(self.state.recents, place))[:RECENTS_MAX]
            self._set(
                status=READY, forecast=forecast, error=None, city=_name(target),
                recents=recents, from_cache=False, on_device_location=False,
                air_status=self._air_pending(forecast),
            )
            await self._prefs.set(PREF_CITY, _name(target))
            await self._put_places(PREF_PLACE, (place,))
            await self._put_places(PREF_RECENTS, recents)
            await self._save_forecast(forecast)
            await self._load_air_quality(request_id, forecast)
            return

        if request_id != self._request_id:
            return

        same = self._shown_target is not None and _key(target) == _key(self._shown_target)
        self._set(
            status=ERROR,
            error=error,
            forecast=self.state.forecast if same else None,
            from_cache=self.state.from_cache and same,
            on_device_location=self.state.on_device_location and same,
        )

    def _air_pending(self, forecast: WeatherData) -> LoadStatus:

        if self._fetch_air is None:
            return IDLE
        return READY if forecast.air_quality is not None else LOADING

    async def _load_air_quality(self, request_id: int, forecast: WeatherData, save: bool = True) -> None:

        if self._fetch_air is None:
            return
        try:
            air = await asyncio.to_thread(self._fetch_air, forecast.place)
        except Exception as err: 
            log.info("air quality unavailable for %s: %s", forecast.place.label, err)
            air = None

        if request_id != self._request_id or self.state.forecast is not forecast:
            return
        status = READY if air is not None else ERROR
        if air == forecast.air_quality:
            self._set(air_status=status)
        else: 
            self._set(forecast=replace(forecast, air_quality=air), air_status=status)
            if save:
                await self._save_forecast(self.state.forecast)
