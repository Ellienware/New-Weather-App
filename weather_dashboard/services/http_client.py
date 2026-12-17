from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any, Protocol

import requests

from ..config import REQUEST_ATTEMPTS, REQUEST_TIMEOUT, RETRY_DELAY, RETRY_STATUSES
from ..errors import (
    DATA_MESSAGE,
    OFFLINE_MESSAGE,
    RATE_LIMIT_MESSAGE,
    TIMEOUT_MESSAGE,
    UNREACHABLE_MESSAGE,
    ErrorKind,
    WeatherError,
)

log = logging.getLogger(__name__)


class Response(Protocol):
    """The part of requests.Response this module uses."""

    status_code: int

    def json(self) -> Any: ...

    def raise_for_status(self) -> None: ...


class HttpGet(Protocol):
    def __call__(self, url: str, *, params: Mapping[str, Any], timeout: float,
                 **kwargs: Any) -> Response: ...


@contextmanager
def translate_errors() -> Iterator[None]:
    """Turn every failure inside the block into a user-safe WeatherError: network
    problems by type, and parsing problems (missing keys, wrong types) as DATA."""
    try:
        yield
    except WeatherError:
        raise
    except requests.exceptions.Timeout as err:
        raise WeatherError(TIMEOUT_MESSAGE, ErrorKind.TIMEOUT) from err
    except requests.exceptions.ConnectionError as err:
        raise WeatherError(OFFLINE_MESSAGE, ErrorKind.NETWORK) from err
    except requests.exceptions.RequestException as err:
        raise WeatherError(UNREACHABLE_MESSAGE, ErrorKind.NETWORK) from err
    except (KeyError, IndexError, ValueError, TypeError, AttributeError) as err:
        log.debug("parse error: %r", err)
        raise WeatherError(DATA_MESSAGE, ErrorKind.DATA) from err


def http_error_message(response: Response) -> str:
    """Friendly text for a 4xx/5xx, including Open-Meteo's own reason if given."""
    status = response.status_code
    if status == 429:
        return RATE_LIMIT_MESSAGE
    try:
        body = response.json()
        reason = body.get("reason") if isinstance(body, dict) else None
    except ValueError:  # body wasn't JSON; fall back to the status code
        reason = None
    if reason:
        return f"The weather service returned an error ({status}): {reason}"
    return f"The weather service returned an error ({status})."


class HttpClient:
    def __init__(
        self,
        get: HttpGet = requests.get,
        *,
        timeout: float = REQUEST_TIMEOUT,
        attempts: int = REQUEST_ATTEMPTS,
        retry_delay: float = RETRY_DELAY,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self._get = get
        self.timeout = timeout
        self.attempts = attempts
        self.retry_delay = retry_delay
        self._sleep = sleep

    def send(self, url: str, params: Mapping[str, Any],
             headers: Mapping[str, str] | None = None) -> Response:
        """GET with one delayed retry for a dropped connection or a 5xx. 4xx and
        timeouts are never retried. Raises requests exceptions unchanged.
        `headers` are only passed on when given (most APIs need none)."""
        extra = {"headers": dict(headers)} if headers else {}
        attempt = 1
        while True:
            try:
                response = self._get(url, params=params, timeout=self.timeout, **extra)
            except requests.exceptions.ConnectionError as err:
                # ConnectTimeout is both a ConnectionError and a Timeout: don't retry it.
                if attempt >= self.attempts or isinstance(err, requests.exceptions.Timeout):
                    raise
                log.debug("connection failed (%r); retrying %s", err, url)
            else:
                if attempt >= self.attempts or response.status_code not in RETRY_STATUSES:
                    return response
                log.debug("HTTP %s; retrying %s", response.status_code, url)
            attempt += 1
            self._sleep(self.retry_delay)

    def get_json(self, url: str, params: Mapping[str, Any],
                 headers: Mapping[str, str] | None = None) -> Any:
        """Decoded JSON body. HTTP errors and invalid JSON become WeatherError;
        network errors propagate (wrap calls in translate_errors())."""
        response = self.send(url, params, headers)
        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as err:
            raise WeatherError(http_error_message(response), ErrorKind.HTTP) from err
        try:
            return response.json()
        except ValueError as err:
            # Includes requests' JSONDecodeError, which is *also* a RequestException and
            # would otherwise be misreported as "couldn't reach the weather service".
            log.debug("invalid JSON from %s: %r", url, err)
            raise WeatherError(DATA_MESSAGE, ErrorKind.DATA) from err
