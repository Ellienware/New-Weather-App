from __future__ import annotations

from collections.abc import Awaitable, Callable

import flet as ft

from ..theme import RADIUS_TILE, SPACE_S, TYPE_BODY, TYPE_CAPTION
from .shared import EventHandler, caption

BUTTON_LABEL = "Use my current location"
BUSY_LABEL = "Finding your location…"
CONSENT_TITLE = "Use your location?"
WHY_TEXT = (
    "Your location is used once, each time you press “Use my current location”, "
    "to show the weather where you are, without typing a city."
)
PRIVACY_POINTS = (
    "It is rounded to about 1 km first. That is all a forecast needs.",
    "The rounded position goes to Open-Meteo for the forecast and to OpenStreetMap "
    "to find the name of the place.",
    "It is never saved on this device or used in the background. Turn it off any "
    "time in Settings.",
)
SETTINGS_TEXT = "Show the weather where you are with the “Use my current location” button."
SETTINGS_PRIVACY = (
    "Only when you press it: your position is rounded to about 1 km, sent to Open-Meteo "
    "(forecast) and OpenStreetMap (place name), and never saved or used in the background."
)

ToggleHandler = Callable[[bool], Awaitable[None]]


class LocationButton:

    def __init__(self, on_click: EventHandler):
        self.icon = ft.Icon(ft.Icons.MY_LOCATION_ROUNDED, size=16, color=ft.Colors.PRIMARY)
        self.ring = ft.ProgressRing(width=14, height=14, stroke_width=2, visible=False)
        self.label = ft.Text(BUTTON_LABEL, size=13, weight=ft.FontWeight.W_500)
        self.control = ft.Chip(
            label=self.label,
            leading=ft.Row([self.icon, self.ring], spacing=0, tight=True),
            on_click=on_click,
            tooltip="Show the weather where you are (Alt+L)",
            visible=False,
        )

    def update(self, visible: bool, busy: bool) -> None:
        self.control.visible = visible
        self.control.disabled = busy
        self.icon.visible = not busy
        self.ring.visible = busy
        self.label.value = BUSY_LABEL if busy else BUTTON_LABEL


class LocationConsentDialog:


    def __init__(self, on_allow: EventHandler, on_search: EventHandler, on_cancel: EventHandler):
        self.platform_note = caption("")
        points = [
            ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE_ROUNDED, size=18, color=ft.Colors.PRIMARY),
                    ft.Text(point, size=TYPE_BODY, expand=True)],
                   spacing=10, vertical_alignment=ft.CrossAxisAlignment.START)
            for point in PRIVACY_POINTS
        ]
        self.allow = ft.FilledButton("Continue", icon=ft.Icons.MY_LOCATION_ROUNDED, on_click=on_allow)
        self.control = ft.AlertDialog(
            icon=ft.Icon(ft.Icons.LOCATION_ON_ROUNDED, color=ft.Colors.PRIMARY),
            title=ft.Text(CONSENT_TITLE),
            content=ft.Column(
                [ft.Text(WHY_TEXT, size=TYPE_BODY), *points, self.platform_note],
                tight=True, spacing=12, width=400,
            ),
            actions=[
                ft.TextButton("Search instead", on_click=on_search),
                ft.TextButton("Not now", on_click=on_cancel),
                self.allow,
            ],
            scrollable=True,
        )

    def update(self, platform_note: str) -> None:
        self.platform_note.value = platform_note


class LocationSettings:

    def __init__(self, on_toggle: ToggleHandler):
        async def changed(e: ft.Event[ft.Switch]) -> None:
            await on_toggle(bool(e.control.value))

        self.switch = ft.Switch(label=BUTTON_LABEL, value=True, on_change=changed)
        self.support = caption("")
        self.control = ft.Container(
            padding=12,
            border_radius=RADIUS_TILE,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            content=ft.Column(
                [
                    ft.Row([ft.Icon(ft.Icons.MY_LOCATION_ROUNDED, size=18, color=ft.Colors.PRIMARY),
                            ft.Text("Location", size=TYPE_BODY, weight=ft.FontWeight.W_600)],
                           spacing=SPACE_S),
                    self.switch,
                    caption(SETTINGS_TEXT),
                    caption(SETTINGS_PRIVACY, size=TYPE_CAPTION),
                    self.support,
                ],
                spacing=6,
            ),
        )

    def update(self, enabled: bool, supported: bool, explanation: str) -> None:
        self.switch.value = enabled and supported
        self.switch.disabled = not supported
        self.support.value = explanation
        self.support.color = ft.Colors.ON_SURFACE_VARIANT if supported else ft.Colors.ERROR
