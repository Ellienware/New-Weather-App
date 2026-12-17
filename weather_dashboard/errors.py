from __future__ import annotations

from enum import Enum


class ErrorKind(str, Enum):

    NETWORK = "network"
    TIMEOUT = "timeout"
    NOT_FOUND = "not_found"
    HTTP = "http"
    DATA = "data"
    INPUT = "input"
    UNKNOWN = "unknown"
    # Device location
    LOCATION_DENIED = "location_denied" 
    LOCATION_BLOCKED = "location_blocked" 
    LOCATION_OFF = "location_off"
    LOCATION_UNAVAILABLE = "location_unavailable"
    LOCATION_TIMEOUT = "location_timeout"
    LOCATION_UNSUPPORTED = "location_unsupported"
    LOCATION_DISABLED = "location_disabled"


LOCATION_KINDS = frozenset({
    ErrorKind.LOCATION_DENIED, ErrorKind.LOCATION_BLOCKED, ErrorKind.LOCATION_OFF,
    ErrorKind.LOCATION_UNAVAILABLE, ErrorKind.LOCATION_TIMEOUT, ErrorKind.LOCATION_UNSUPPORTED,
    ErrorKind.LOCATION_DISABLED,
})

NOT_RETRYABLE = frozenset({
    ErrorKind.NOT_FOUND, ErrorKind.INPUT, ErrorKind.LOCATION_BLOCKED,
    ErrorKind.LOCATION_UNSUPPORTED, ErrorKind.LOCATION_DISABLED,
})

EMPTY_CITY_MESSAGE = "Please type a city name first."
DATA_MESSAGE = "Received unexpected data from the weather service."
TIMEOUT_MESSAGE = "The weather service took too long to respond. Please try again."
OFFLINE_MESSAGE = "No internet connection. Check your network and press Retry."
UNREACHABLE_MESSAGE = "Couldn't reach the weather service. Please try again."
RATE_LIMIT_MESSAGE = "Too many requests right now. Please wait a moment and try again."
UNEXPECTED_MESSAGE = "Something unexpected went wrong. Please try again."

LOCATION_MESSAGES = {
    ErrorKind.LOCATION_DENIED: "Location permission was not given, so the weather where you are "
                               "can't be shown. Search for a city instead, or press Retry to be asked again.",
    ErrorKind.LOCATION_BLOCKED: "Location access is blocked for this app. Allow it in your device "
                                "settings, or search for a city instead.",
    ErrorKind.LOCATION_OFF: "Location services are turned off on this device. Turn them on, "
                            "or search for a city instead.",
    ErrorKind.LOCATION_UNAVAILABLE: "Your location couldn't be found right now. Try again, "
                                    "or search for a city instead.",
    ErrorKind.LOCATION_TIMEOUT: "Finding your location took too long. Try again (a clear view of "
                                "the sky or Wi-Fi helps), or search for a city instead.",
    ErrorKind.LOCATION_UNSUPPORTED: "Location isn't available on this device. Search for a city instead.",
    ErrorKind.LOCATION_DISABLED: "Location is turned off in Settings. Search for a city, or turn it "
                                 "back on in Settings.",
}

WEB_LOCATION_HINT = " Browsers only share location with secure (https://) pages."

WEB_LOCATION_BLOCKED_MESSAGE = (
    "Your browser is blocking location for this site. Allow it in the site settings (the icon "
    "next to the address bar) and press the button again, or search for a city instead."
)


def location_error(kind: ErrorKind, extra: str = "") -> WeatherError:
   
    return WeatherError(LOCATION_MESSAGES[kind] + extra, kind)


class WeatherError(Exception):

    def __init__(self, message: str, kind: ErrorKind = ErrorKind.UNKNOWN):
        super().__init__(message)
        self.kind = ErrorKind(kind)

    @property
    def retryable(self) -> bool:
        return self.kind not in NOT_RETRYABLE

    @property
    def is_location(self) -> bool:
        return self.kind in LOCATION_KINDS

    @property
    def auto_retryable(self) -> bool:
        return self.retryable and not self.is_location
