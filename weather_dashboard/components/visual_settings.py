"""The "Weather visuals" section of Settings: Animated, Still or Off."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import flet as ft

from ..theme import RADIUS_TILE, SPACE_S, TYPE_BODY
from .shared import caption
from .weather_scene import ANIMATED, OFF, STILL

ModeHandler = Callable[[str], Awaitable[None]]
CHOICES = ((ANIMATED, "Animated", "Moving sun, clouds, rain and snow"),
           (STILL, "Still", "The same scene without movement"),
           (OFF, "Off", "Plain colours only"))
HELP_TEXT = "Effects behind the current weather that match the conditions. Text always stays readable."
REDUCED_NOTE = "Your device asks for reduced motion, so the visuals stay still."


class VisualSettings:
    def __init__(self, on_change: ModeHandler):
        async def changed(e: ft.Event[ft.SegmentedButton]) -> None:
            if e.control.selected:
                await on_change(e.control.selected[0])

        self.buttons = ft.SegmentedButton(
            segments=[ft.Segment(value=value, label=ft.Text(label), tooltip=tip)
                      for value, label, tip in CHOICES],
            selected=[ANIMATED],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            on_change=changed,
        )
        self.note = caption(REDUCED_NOTE, visible=False)
        self.control = ft.Container(
            padding=12,
            border_radius=RADIUS_TILE,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            content=ft.Column(
                [
                    ft.Row([ft.Icon(ft.Icons.AUTO_AWESOME_ROUNDED, size=18, color=ft.Colors.PRIMARY),
                            ft.Text("Weather visuals", size=TYPE_BODY, weight=ft.FontWeight.W_600)],
                           spacing=SPACE_S),
                    self.buttons,
                    caption(HELP_TEXT),
                    self.note,
                ],
                spacing=8,
            ),
        )

    def update(self, mode: str, reduced_motion: bool) -> None:
        self.buttons.selected = [mode]
        self.note.visible = reduced_motion and mode == ANIMATED
