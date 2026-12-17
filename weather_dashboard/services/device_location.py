from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from ..config import (
    LOCATION_CHECK_TIMEOUT,
    LOCATION_DECIMALS,
    LOCATION_PERMISSION_TIMEOUT,
    LOCATION_POSITION_TIMEOUT,
)
from ..errors import (
    WEB_LOCATION_BLOCKED_MESSAGE,
    WEB_LOCATION_HINT,
    ErrorKind,
    WeatherError,
    location_error,
)
from ..models import Coordinates

log = logging.getLogger(__name__)


DENIED, DENIED_FOREVER = "denied", "deniedForever"
WHILE_IN_USE, ALWAYS, UNABLE_TO_DETERMINE = "whileInUse", "always", "unableToDetermine"
GRANTED = frozenset({WHILE_IN_USE, ALWAYS})

SUPPORTED_NATIVE = frozenset({"android", "ios", "macos", "windows"})


class GeolocatorLike(Protocol):

    async def is_location_service_enabled(self) -> bool: ...
    async def get_permission_status(self) -> Any: ...
    async def request_permission(self) -> Any: ...
    async def get_current_position(self, configuration: Any = None) -> Any: ...


@dataclass(frozen=True)
class LocationSupport:
    supported: bool
    explanation: str 
    can_open_settings: bool = False 
    web: bool = False


def has_geolocator_package() -> bool:
    try:
        import flet_geolocator 
    except ImportError:
        return False
    return True


def platform_support(platform: str | None, web: bool, has_package: bool = True) -> LocationSupport:

    if not has_package:
        return LocationSupport(False, "Location needs the flet-geolocator package, which isn't installed. "
                                      "Search for a city instead.")
    if web:
        return LocationSupport(True, "Your browser will ask whether to share your location. Browsers only "
                                     "allow this on secure (https://) pages.", web=True)
    if platform in SUPPORTED_NATIVE:
        return LocationSupport(True, "Your device will ask for permission the first time.",
                               can_open_settings=True)
    if platform == "linux":
        return LocationSupport(False, "The Linux desktop app can't read your location (Flet's location "
                                      "plugin doesn't support Linux). Search for a city instead.")
    return LocationSupport(False, "Location isn't available on this device. Search for a city instead.")


def _status(value: Any) -> str:
    return str(getattr(value, "value", value))


def _classify(err: BaseException) -> ErrorKind:

    text = f"{type(err).__name__} {err}".lower()
    if isinstance(err, (asyncio.TimeoutError, TimeoutError)) or "timed out" in text or "timeout" in text:
        return ErrorKind.LOCATION_TIMEOUT
    if "denied" in text or "permission" in text:
        return ErrorKind.LOCATION_DENIED
    if "disabled" in text or "service" in text and "off" in text:
        return ErrorKind.LOCATION_OFF
    if any(word in text for word in ("unsupported", "not supported", "unknown control", "missingplugin",
                                     "not implemented", "unimplemented", "no implementation")):
        return ErrorKind.LOCATION_UNSUPPORTED
    return ErrorKind.LOCATION_UNAVAILABLE


class DeviceLocator:
    def __init__(
        self,
        make_geolocator: Callable[[], GeolocatorLike],
        support: LocationSupport,
        *,
        decimals: int = LOCATION_DECIMALS,
        position_timeout: float = LOCATION_POSITION_TIMEOUT,
        permission_timeout: float = LOCATION_PERMISSION_TIMEOUT,
        check_timeout: float = LOCATION_CHECK_TIMEOUT,
        configuration: Any = None,
    ):
        self._make = make_geolocator
        self._geolocator: GeolocatorLike | None = None
        self.support = support
        self.decimals = decimals
        self.position_timeout = position_timeout
        self.permission_timeout = permission_timeout
        self.check_timeout = check_timeout
        self._configuration = configuration

    @property
    def geolocator(self) -> GeolocatorLike:
        if self._geolocator is None:
            self._geolocator = self._make()
        return self._geolocator

    async def _ask(self, call: Awaitable[Any], timeout: float) -> Any:
        return await asyncio.wait_for(call, timeout)

    def _error(self, kind: ErrorKind) -> WeatherError:
        if self.support.web and kind == ErrorKind.LOCATION_BLOCKED:
            return WeatherError(WEB_LOCATION_BLOCKED_MESSAGE, kind)
        hint = WEB_LOCATION_HINT if kind == ErrorKind.LOCATION_DENIED and self.support.web else ""
        return location_error(kind, hint)

    async def locate(self) -> Coordinates:

        if not self.support.supported:
            raise self._error(ErrorKind.LOCATION_UNSUPPORTED)
        try:
            return await self._locate()
        except WeatherError:
            raise
        except Exception as err: 
            kind = _classify(err)
            log.info("location failed (%s): %s", kind.value, type(err).__name__)
            raise self._error(kind) from err

    async def _locate(self) -> Coordinates:
        geo = self.geolocator
        if not self.support.web: 
            if not await self._ask(geo.is_location_service_enabled(), self.check_timeout):
                raise self._error(ErrorKind.LOCATION_OFF)
        status = _status(await self._ask(geo.get_permission_status(), self.check_timeout))
        if status == DENIED_FOREVER:
            raise self._error(ErrorKind.LOCATION_BLOCKED)
        if status not in GRANTED:
 
            status = _status(await self._ask(geo.request_permission(), self.permission_timeout))
            if status == DENIED_FOREVER:
                raise self._error(ErrorKind.LOCATION_BLOCKED)
            if status == DENIED:
                raise self._error(ErrorKind.LOCATION_DENIED)
     
        try:
            position = await self._ask(geo.get_current_position(self._configuration), self.position_timeout)
        except (asyncio.TimeoutError, TimeoutError) as err:
            raise self._error(ErrorKind.LOCATION_TIMEOUT) from err
        latitude: Any = getattr(position, "latitude", None)
        longitude: Any = getattr(position, "longitude", None)
        try:

            return Coordinates.approximate(latitude, longitude, self.decimals)
        except (TypeError, ValueError) as err:
            raise self._error(ErrorKind.LOCATION_UNAVAILABLE) from err

    async def open_settings(self, kind: ErrorKind) -> bool:

        if not self.support.can_open_settings:
            return False
        geo: Any = self.geolocator
        try:
            if kind == ErrorKind.LOCATION_OFF:
                return bool(await self._ask(geo.open_location_settings(), self.check_timeout))
            return bool(await self._ask(geo.open_app_settings(), self.check_timeout))
        except Exception as err:
            log.info("couldn't open settings: %s", type(err).__name__)
            return False


def flet_geolocator_factory(page: Any) -> Callable[[], GeolocatorLike]:


    def make() -> GeolocatorLike:
        import flet_geolocator as ftg

        geolocator = ftg.Geolocator(
            configuration=ftg.GeolocatorConfiguration(accuracy=ftg.GeolocatorPositionAccuracy.LOW)
        )
        if geolocator not in page.services: 
            page.services.append(geolocator)
            page.update()
        return geolocator

    return make
