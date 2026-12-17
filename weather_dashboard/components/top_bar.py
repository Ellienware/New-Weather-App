"""The app bar: brand, search and actions.

Desktops show everything in one row. Tablets put the search on its own full-width
row under the brand and actions. Phones do the same but keep only the most used
actions in view; the rest move into a ⋮ menu, so every touch target stays at least
48 px without overflowing.
"""

from __future__ import annotations

from collections.abc import Sequence

import flet as ft

from ..theme import DESKTOP, MOBILE, RADIUS_PILL, SPACE_M, SPACE_S, TOUCH_TARGET, TYPE_CAPTION
from .search_bar import SearchBar
from .shared import EventHandler

TAGLINE = "Live conditions, anywhere"


class TopBar:
    def __init__(
        self,
        search: SearchBar,
        actions: Sequence[ft.Control],
        compact_actions: Sequence[ft.Control],
        menu_items: Sequence[tuple[str, ft.IconData, EventHandler]],
    ):
        """`actions`: buttons shown on wide screens, in order. `compact_actions`:
        the subset kept visible on phones; `menu_items` (label, icon, handler)
        reach everything else from the ⋮ menu there."""
        self.search = search
        self.actions = list(actions)
        self.compact_actions = list(compact_actions)
        self.logo = ft.Container(
            width=40, height=40, border_radius=RADIUS_PILL, alignment=ft.Alignment.CENTER,
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                colors=[ft.Colors.PRIMARY, ft.Colors.TERTIARY],
            ),
            content=ft.Icon(ft.Icons.WB_SUNNY_ROUNDED, size=22, color=ft.Colors.ON_PRIMARY),
        )
        self.title = ft.Text("Weather", size=22, weight=ft.FontWeight.W_700)
        self.tagline = ft.Text(TAGLINE, size=TYPE_CAPTION, color=ft.Colors.ON_SURFACE_VARIANT)
        self.brand = ft.Row(
            [self.logo, ft.Column([self.title, self.tagline], spacing=0, tight=True)],
            spacing=SPACE_M, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self.menu_entries: list[ft.PopupMenuItem] = [
            ft.PopupMenuItem(content=label, icon=icon, on_click=handler)
            for label, icon, handler in menu_items
        ]
        self.menu = ft.PopupMenuButton(
            icon=ft.Icons.MORE_VERT_ROUNDED, tooltip="More options", items=self.menu_entries,
            width=TOUCH_TARGET, height=TOUCH_TARGET,
        )
        self.control = ft.Column(spacing=SPACE_M)
        self.mode: str | None = None
        self.compose(DESKTOP)

    def set_menu_label(self, index: int, label: str) -> None:
        self.menu_entries[index].content = label

    @property
    def compact(self) -> bool:
        return self.mode == MOBILE

    def compose(self, mode: str) -> None:
        """Lay the bar out for a layout mode (theme.MOBILE / TABLET / DESKTOP)."""
        if mode == self.mode:
            return
        self.mode = mode
        compact = mode == MOBILE
        self.tagline.visible = not compact
        self.search.set_compact(compact)
        if mode == DESKTOP:
            self.control.controls = [
                ft.Row(
                    [
                        self.brand,
                        ft.Container(self.search.control, expand=True,
                                     padding=ft.Padding.symmetric(horizontal=SPACE_S)),
                        ft.Row(self.actions, spacing=2, tight=True),
                    ],
                    spacing=SPACE_M, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ]
            return
        actions = [*self.compact_actions, self.menu] if compact else self.actions
        self.control.controls = [
            ft.Row(
                [ft.Container(self.brand, expand=True), ft.Row(actions, spacing=0, tight=True)],
                spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            self.search.control,
        ]
