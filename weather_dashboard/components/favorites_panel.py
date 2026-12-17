"""The Favourites section: compact live weather cards for saved cities.

Tap a card to open the city; drag to reorder (or use the ⋮ menu, which also
works with a keyboard or screen reader); remove from the same menu.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import flet as ft

from ..config import FAVORITES_MAX
from ..models import Place
from ..presentation.city_summary import CitySummaryView
from ..theme import RADIUS_TILE, STAR_COLOR, TOUCH_TARGET
from ..utils.formatter import DASH
from .shared import EventHandler, PickHandler, hoverable, icon_for

MoveHandler = Callable[[int, int], Awaitable[None]]  # (old index, new index)
StepHandler = Callable[[Place, int], Awaitable[None]]  # (place, -1 up / +1 down)

EMPTY_TEXT = "Tap the star on a city's weather card to keep it here, with its weather at a glance."


class FavoritesPanel:
    def __init__(
        self,
        on_open: PickHandler,
        on_remove: PickHandler,
        on_move: MoveHandler,
        on_step: StepHandler,
        on_retry: PickHandler,
        on_refresh: EventHandler,
        on_compare: EventHandler,
        on_close: EventHandler | None = None,
    ):
        self._on_open, self._on_remove, self._on_retry = on_open, on_remove, on_retry
        self._on_move, self._on_step = on_move, on_step
        self.places: tuple[Place, ...] = ()
        self.views: tuple[CitySummaryView, ...] = ()
        self.cards: dict[str, ft.Container] = {}
        self.count = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.refresh_button = ft.IconButton(
            icon=ft.Icons.REFRESH_ROUNDED, tooltip="Refresh favourites", on_click=on_refresh,
            width=TOUCH_TARGET, height=TOUCH_TARGET,
        )
        self.compare_button = ft.TextButton(
            "Compare", icon=ft.Icons.COMPARE_ARROWS_ROUNDED, on_click=on_compare,
            tooltip="Compare cities side by side (Alt+C)", height=TOUCH_TARGET,
        )
        self.close_button = ft.IconButton(
            icon=ft.Icons.CLOSE_ROUNDED, tooltip="Close favourites (Esc)", on_click=on_close,
            visible=on_close is not None, width=TOUCH_TARGET, height=TOUCH_TARGET,
        )
        self.empty = ft.Container(
            padding=ft.Padding.symmetric(vertical=24, horizontal=8),
            content=ft.Column(
                [ft.Icon(ft.Icons.STAR_BORDER_ROUNDED, size=40, color=ft.Colors.ON_SURFACE_VARIANT),
                 ft.Text(EMPTY_TEXT, size=13, color=ft.Colors.ON_SURFACE_VARIANT,
                         text_align=ft.TextAlign.CENTER)],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10,
            ),
        )
        # Our own handle on the left: the built-in one sits on top of the ⋮ menu.
        self.list = ft.ReorderableListView(
            controls=[], on_reorder=self._reorder, spacing=8, show_default_drag_handles=False
        )
        # Lives in the side drawer, so no card of its own.
        self.control = ft.Container(
            padding=ft.Padding.only(left=20, right=12, top=16, bottom=20),
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Icon(ft.Icons.STAR_ROUNDED, size=22, color=STAR_COLOR),
                            ft.Text("Favourites", size=20, weight=ft.FontWeight.W_600),
                            self.count,
                            ft.Container(expand=True),
                            self.close_button,
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Row([self.compare_button, ft.Container(expand=True), self.refresh_button],
                           vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    self.empty,
                    self.list,
                ],
                spacing=10,
            ),
        )

    async def _reorder(self, e: ft.OnReorderEvent) -> None:
        if e.old_index is not None and e.new_index is not None and e.old_index != e.new_index:
            await self._on_move(e.old_index, e.new_index)

    def _menu(self, place: Place, view: CitySummaryView, index: int) -> ft.PopupMenuButton:
        def action(handler: Callable[[], Awaitable[None]]) -> Callable[[object], Awaitable[None]]:
            async def on_click(e: object) -> None:
                await handler()

            return on_click

        items = [
            ft.PopupMenuItem(content="Move up", icon=ft.Icons.ARROW_UPWARD, disabled=index == 0,
                             on_click=action(lambda: self._on_step(place, -1))),
            ft.PopupMenuItem(content="Move down", icon=ft.Icons.ARROW_DOWNWARD,
                             disabled=index == len(self.places) - 1,
                             on_click=action(lambda: self._on_step(place, 1))),
        ]
        if view.failed and view.retryable:
            items.append(ft.PopupMenuItem(content="Try again", icon=ft.Icons.REFRESH,
                                          on_click=action(lambda: self._on_retry(place))))
        items.append(ft.PopupMenuItem(content="Remove from favourites", icon=ft.Icons.DELETE_OUTLINE,
                                      on_click=action(lambda: self._on_remove(place))))
        return ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, tooltip=f"Options for {place.name}", items=items)

    def _card(self, place: Place, view: CitySummaryView, index: int) -> ft.Container:
        async def open_city(e: object) -> None:
            await self._on_open(place)

        if view.loading and view.temp == DASH:
            leading: ft.Control = ft.ProgressRing(width=24, height=24, stroke_width=2.5,
                                                  semantics_label=f"Loading {place.name}")
        elif view.failed:
            leading = ft.Icon(ft.Icons.SYNC_PROBLEM_ROUNDED, size=28, color=ft.Colors.ERROR,
                              tooltip=view.error)
        else:
            leading = ft.Icon(icon_for(view.icon), size=30, color=ft.Colors.PRIMARY,
                              tooltip=view.description, semantics_label=view.description)
        detail = view.status or view.description
        card = hoverable(ft.Container(
            key=view.key,
            padding=ft.Padding.only(left=2, top=10, bottom=10, right=4),
            border_radius=RADIUS_TILE,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            ink=True,
            on_click=open_city,
            opacity=0.6 if view.loading and view.temp != DASH else 1,
            tooltip=f"Show weather for {place.full_label}",
            content=ft.Row(
                [
                    ft.ReorderableDragHandle(
                        content=ft.Icon(ft.Icons.DRAG_INDICATOR_ROUNDED, size=18, opacity=0.45),
                        mouse_cursor=ft.MouseCursor.GRAB,
                        tooltip="Drag to reorder",
                    ),
                    ft.Container(leading, width=32, alignment=ft.Alignment.CENTER),
                    ft.Column(
                        [
                            ft.Text(view.name, weight=ft.FontWeight.W_600, size=15,
                                    max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                            ft.Text(detail, size=12, opacity=0.7, max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                    color=ft.Colors.ERROR if view.failed else None),
                        ],
                        spacing=2,
                        expand=True,
                    ),
                    ft.Column(
                        [
                            ft.Text(view.temp, size=20, weight=ft.FontWeight.W_600),
                            ft.Text(view.high_low, size=11, opacity=0.7, visible=bool(view.high_low)),
                        ],
                        spacing=0,
                        horizontal_alignment=ft.CrossAxisAlignment.END,
                    ),
                    self._menu(place, view, index),
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        ))
        self.cards[view.key] = card
        return card

    def update(self, places: tuple[Place, ...], views: tuple[CitySummaryView, ...]) -> None:
        """`views[i]` describes `places[i]` (same order: the user's order)."""
        if places == self.places and views == self.views:
            return
        self.places, self.views = places, views
        self.cards = {}
        self.list.controls = [self._card(p, v, i) for i, (p, v) in enumerate(zip(places, views, strict=True))]
        self.count.value = f"{len(places)}/{FAVORITES_MAX}" if places else ""
        self.empty.visible = not places
        self.list.visible = bool(places)
        self.refresh_button.visible = bool(places)
