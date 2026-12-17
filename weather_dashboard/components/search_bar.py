"""City search box and the search-as-you-type suggestion list."""

from __future__ import annotations

import flet as ft

from ..models import Place
from ..theme import RADIUS_CARD, RADIUS_TILE, TOUCH_TARGET
from ..utils.formatter import DASH
from .shared import EventHandler, PickHandler


class SearchBar:
    def __init__(
        self,
        value: str,
        on_search: EventHandler,
        style: ft.ButtonStyle,
        on_change: EventHandler | None = None,
    ):
        self.field = ft.TextField(
            hint_text="Search a city…",
            value=value,
            prefix_icon=ft.Icons.SEARCH_ROUNDED,
            filled=True,
            fill_color=ft.Colors.SURFACE_CONTAINER,
            # Rounded, no visible outline. (The old border_radius/border_color
            # arguments are deprecated in Flet 1.x and removed in 1.3.)
            border=ft.OutlineInputBorder(
                border_radius=RADIUS_TILE, side=ft.BorderSide(width=0, color=ft.Colors.TRANSPARENT)
            ),
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=14),
            expand=True,
            on_submit=on_search,
            on_change=on_change,
            tooltip="Search for a city (shortcut: /)",
        )
        # Wide screens: a labelled button. Phones: a 48 px icon button.
        self.button = ft.FilledButton("Search", icon=ft.Icons.ARROW_FORWARD_ROUNDED, on_click=on_search,
                                      style=style, tooltip="Search", height=TOUCH_TARGET)
        self.icon_button = ft.IconButton(
            icon=ft.Icons.ARROW_FORWARD_ROUNDED, on_click=on_search, tooltip="Search",
            style=ft.ButtonStyle(bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY,
                                 shape=ft.RoundedRectangleBorder(radius=RADIUS_TILE)),
            icon_color=ft.Colors.ON_PRIMARY, width=TOUCH_TARGET + 4, height=TOUCH_TARGET + 4,
            visible=False,
        )
        self.control = ft.Row(
            [self.field, self.button, self.icon_button],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

    def set_compact(self, compact: bool) -> None:
        self.button.visible = not compact
        self.icon_button.visible = compact

    def set_busy(self, busy: bool) -> None:
        """While a search runs: the buttons wait, so a second click can't repeat it."""
        self.button.disabled = self.icon_button.disabled = busy

    @property
    def value(self) -> str:
        return self.field.value or ""

    @value.setter
    def value(self, text: str) -> None:
        self.field.value = text


class SuggestionList:
    """Search-as-you-type matches, with the region so same-named places differ."""

    def __init__(self, on_pick: PickHandler, on_close: EventHandler):
        self._on_pick = on_pick
        self.places: tuple[Place, ...] = ()
        self.list = ft.Column(spacing=0)
        self.control = ft.Container(
            visible=False,
            border_radius=RADIUS_CARD,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            padding=ft.Padding.symmetric(vertical=6),
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Container(
                                ft.Text("Matching places", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                                padding=ft.Padding.only(left=16),
                                expand=True,
                            ),
                            ft.IconButton(
                                icon=ft.Icons.CLOSE_ROUNDED, icon_size=18, on_click=on_close,
                                tooltip="Hide suggestions (Esc)",
                            ),
                        ],
                    ),
                    self.list,
                ],
                spacing=0,
            ),
        )

    def _tile(self, place: Place) -> ft.ListTile:
        async def on_click(e: object) -> None:
            await self._on_pick(place)

        return ft.ListTile(
            leading=ft.Icon(ft.Icons.LOCATION_ON_ROUNDED, color=ft.Colors.PRIMARY),
            title=ft.Text(place.name, weight=ft.FontWeight.W_500),
            subtitle=ft.Text(place.region or DASH, size=12),
            dense=True,
            on_click=on_click,
            tooltip=f"Show weather for {place.full_label}",
        )

    def update(self, places: tuple[Place, ...]) -> None:
        if places != self.places:
            self.places = places
            self.list.controls = [self._tile(p) for p in places]
        self.control.visible = bool(places)
