"""Rows of place chips: quick picks / favourites, and recent places."""

from __future__ import annotations

from collections.abc import Iterable

import flet as ft

from ..models import Place
from .shared import PickHandler, PickItem


def item_label(item: PickItem) -> str:
    return item.name if isinstance(item, Place) else item


def item_tooltip(item: PickItem) -> str:
    return f"Show weather for {item.full_label if isinstance(item, Place) else item}"


class PlaceChips:
    """A wrapping row of chips. Items are city names (searched) or exact Places.

    With `on_remove`, each chip gets a small ✕ (used for recent places).
    """

    def __init__(
        self,
        items: Iterable[PickItem],
        on_pick: PickHandler,
        on_remove: PickHandler | None = None,
        icon: ft.IconData | None = None,
    ):
        self._on_pick = on_pick
        self._on_remove = on_remove
        self._icon = icon
        self.items: tuple[PickItem, ...] = ()
        self.leading: list[ft.Control] = []  # always first (e.g. "Use my current location")
        self.control = ft.Row(wrap=True, spacing=8, run_spacing=8)
        self.update(items)

    def set_scrolling(self, scrolling: bool) -> None:
        """Phones: one row that scrolls sideways (saves height). Else: wrap."""
        self.control.wrap = not scrolling
        self.control.scroll = ft.ScrollMode.AUTO if scrolling else None

    def _chip(self, item: PickItem) -> ft.Chip:
        async def on_click(e: object) -> None:
            await self._on_pick(item)

        async def on_delete(e: object) -> None:
            if self._on_remove is not None:
                await self._on_remove(item)

        return ft.Chip(
            label=ft.Text(item_label(item), size=13),
            leading=ft.Icon(self._icon, size=16) if self._icon else None,
            on_click=on_click,
            tooltip=item_tooltip(item),
            on_delete=on_delete if self._on_remove else None,
            delete_icon_tooltip=f"Remove {item_label(item)}" if self._on_remove else None,
        )

    def update(self, items: Iterable[PickItem], icon: ft.IconData | None = None) -> None:
        """`icon` (optional) changes the chips' leading icon, e.g. a star for favourites."""
        items = tuple(items)
        if items != self.items or (icon is not None and icon != self._icon):
            self._icon = icon if icon is not None else self._icon
            self.items = items
            self.control.controls = [*self.leading, *(self._chip(i) for i in items)]
        self.control.visible = bool(items) or any(c.visible for c in self.leading)

    def set_leading(self, controls: list[ft.Control]) -> None:
        """Controls shown before the chips (and in the same scrolling row)."""
        self.leading = list(controls)
        self.control.controls = [*self.leading, *(self._chip(i) for i in self.items)]


class LabelledPlaceChips:
    """A small caption ("Recent") above a PlaceChips row; hidden when empty."""

    def __init__(self, label: str, chips: PlaceChips):
        self.chips = chips
        self.control = ft.Column(
            [ft.Text(label, size=12, color=ft.Colors.ON_SURFACE_VARIANT), chips.control], spacing=6,
            visible=False
        )

    def update(self, items: Iterable[PickItem]) -> None:
        self.chips.update(items)
        self.control.visible = bool(self.chips.items)
