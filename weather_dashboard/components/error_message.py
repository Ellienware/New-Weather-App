"""The error banner: message, kind-specific icon and (when it helps) Retry."""

from __future__ import annotations

import flet as ft

from ..errors import ErrorKind, WeatherError
from ..theme import ANIMATION_MS, RADIUS_TILE
from .shared import EventHandler

ERROR_ICONS = {
    ErrorKind.NETWORK: ft.Icons.WIFI_OFF_ROUNDED,
    ErrorKind.TIMEOUT: ft.Icons.TIMER_OFF_ROUNDED,
    ErrorKind.NOT_FOUND: ft.Icons.SEARCH_OFF_ROUNDED,
    ErrorKind.HTTP: ft.Icons.CLOUD_OFF_ROUNDED,
    ErrorKind.LOCATION_DENIED: ft.Icons.LOCATION_DISABLED_ROUNDED,
    ErrorKind.LOCATION_BLOCKED: ft.Icons.LOCATION_DISABLED_ROUNDED,
    ErrorKind.LOCATION_OFF: ft.Icons.LOCATION_OFF_ROUNDED,
    ErrorKind.LOCATION_UNAVAILABLE: ft.Icons.LOCATION_SEARCHING_ROUNDED,
    ErrorKind.LOCATION_TIMEOUT: ft.Icons.TIMER_OFF_ROUNDED,
    ErrorKind.LOCATION_UNSUPPORTED: ft.Icons.LOCATION_DISABLED_ROUNDED,
    ErrorKind.LOCATION_DISABLED: ft.Icons.LOCATION_DISABLED_ROUNDED,
}


class ErrorBanner:
    def __init__(self, on_retry: EventHandler):
        self.icon = ft.Icon(ft.Icons.ERROR_OUTLINE_ROUNDED, color=ft.Colors.ON_ERROR_CONTAINER)
        self.text = ft.Text(color=ft.Colors.ON_ERROR_CONTAINER, expand=True)
        # Same colour as the banner text: the default (primary blue) is hard to read on
        # the error container, and offline starts make this banner common.
        self.retry = ft.TextButton(
            "Retry",
            icon=ft.Icons.REFRESH,
            on_click=on_retry,
            visible=False,
            tooltip="Try again now",
            style=ft.ButtonStyle(
                color=ft.Colors.ON_ERROR_CONTAINER, icon_color=ft.Colors.ON_ERROR_CONTAINER
            ),
        )
        # A second, optional way out (e.g. "Search instead", "Open settings").
        self.action = ft.TextButton(
            visible=False,
            style=ft.ButtonStyle(
                color=ft.Colors.ON_ERROR_CONTAINER, icon_color=ft.Colors.ON_ERROR_CONTAINER
            ),
        )
        # The buttons sit on their own row under the message, so a long message
        # and two buttons fit on any width.
        self.buttons = ft.Row([self.action, self.retry], spacing=4, alignment=ft.MainAxisAlignment.END,
                              visible=False)
        # A live region: screen readers announce the message when it appears.
        self.control = ft.Container(
            visible=False,
            bgcolor=ft.Colors.ERROR_CONTAINER,
            border_radius=RADIUS_TILE,
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            animate_size=ft.Animation(ANIMATION_MS, ft.AnimationCurve.EASE_OUT),
            content=ft.Semantics(
                live_region=True,
                content=ft.Column(
                    [
                        ft.Row([self.icon, self.text], spacing=12,
                               vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        self.buttons,
                    ],
                    spacing=2,
                ),
            ),
        )

    def set_action(self, label: str | None, icon: ft.IconData | None = None,
                   handler: EventHandler | None = None) -> None:
        """Show (or hide, with label None) the banner's second button."""
        self.action.visible = label is not None
        self.action.content = label or ""
        self.action.icon = icon
        self.action.on_click = handler
        self._show_buttons()

    def update(self, error: WeatherError | None) -> None:
        self.control.visible = error is not None
        if error is None:
            return
        self.text.value = str(error)
        self.icon.icon = ERROR_ICONS.get(error.kind, ft.Icons.ERROR_OUTLINE_ROUNDED)
        self.retry.visible = error.retryable
        self._show_buttons()

    def _show_buttons(self) -> None:
        self.buttons.visible = bool(self.retry.visible or self.action.visible)
