from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ..errors import WeatherError
from .location import Place
from .weather import WeatherData


class LoadStatus(str, Enum):
    IDLE = "idle"
    LOADING = "loading"
    READY = "ready"
    ERROR = "error"


@dataclass(frozen=True)
class CityWeather:


    place: Place
    status: LoadStatus = LoadStatus.IDLE
    data: WeatherData | None = None
    error: WeatherError | None = None

    @property
    def is_loading(self) -> bool:
        return self.status is LoadStatus.LOADING

    @property
    def is_stale(self) -> bool:

        return self.status is LoadStatus.ERROR and self.data is not None
