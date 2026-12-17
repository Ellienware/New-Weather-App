from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Any, Protocol

import flet as ft

from ..config import PREFERENCES_TIMEOUT

log = logging.getLogger(__name__)


class Preferences(Protocol):
    async def get(self, key: str, default: Any = None) -> Any: ...
    async def set(self, key: str, value: Any) -> None: ...


class MemoryPreferences:


    def __init__(self, initial: dict[str, Any] | None = None):
        self._data = dict(initial or {})

    async def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    async def set(self, key: str, value: Any) -> None:
        self._data[key] = value


class SharedPreferencesStore:

    def __init__(self, page: ft.Page | None = None, timeout: float = PREFERENCES_TIMEOUT):
        self._page = page
        self.timeout = timeout
        self._backend: Any = None
        self._fallback = MemoryPreferences()

    def _prefs(self) -> Any:
        if self._backend is None:
            self._backend = ft.SharedPreferences()
            if self._page is not None: 
                self._page.services.append(self._backend)
        return self._backend

    async def _resolve(self, result: Any) -> Any:
        if inspect.isawaitable(result):
            return await asyncio.wait_for(result, self.timeout)
        return result

    async def get(self, key: str, default: Any = None) -> Any:
        try:
            value = await self._resolve(self._prefs().get(key))
            return default if value is None else value
        except Exception as err: 
            log.debug("preferences get failed: %r", err)
            return await self._fallback.get(key, default)

    async def set(self, key: str, value: Any) -> None:
        await self._fallback.set(key, value)
        try:
            await self._resolve(self._prefs().set(key, value))
        except Exception as err: 
            log.debug("preferences set failed: %r", err)
