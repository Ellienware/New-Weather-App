from __future__ import annotations

import logging

from ..config import APP_USER_AGENT, REVERSE_GEOCODE_URL, REVERSE_GEOCODE_ZOOM
from ..errors import ErrorKind, WeatherError
from ..models import Coordinates, Place
from .http_client import HttpClient, translate_errors
from .parsers import parse_reverse_place

log = logging.getLogger(__name__)
NO_NAME_MESSAGE = "No place name was found for this location."


class ReverseGeocoder:


    def __init__(self, client: HttpClient, url: str = REVERSE_GEOCODE_URL, user_agent: str = APP_USER_AGENT):
        self._client = client
        self._url = url
        self._headers = {"User-Agent": user_agent}

    def place_at(self, at: Coordinates) -> Place:
 
        with translate_errors():
            data = self._client.get_json(
                self._url,
                {
                    "lat": at.latitude,
                    "lon": at.longitude,
                    "format": "jsonv2",
                    "zoom": REVERSE_GEOCODE_ZOOM,
                    "addressdetails": 1,
                    "accept-language": "en",
                },
                headers=self._headers,
            )
            place = parse_reverse_place(data, at)
        if place is None:
            raise WeatherError(NO_NAME_MESSAGE, ErrorKind.NOT_FOUND)
        return place
