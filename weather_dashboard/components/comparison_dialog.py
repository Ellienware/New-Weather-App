"""Compare cities: pick two or more (favourites, the current city, recent places,
or any city typed in), and see them side by side in the user's units.

Highest and lowest values in each row are marked with ▲ / ▼ and a tooltip (not by
colour alone), and the last column gives the difference between them.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import flet as ft

from ..config import COMPARE_MAX, COMPARE_MIN
from ..models import LoadStatus, Place
from ..presentation.comparison import ComparisonColumn, ComparisonRow, ComparisonTable
from ..theme import RANGE_COOL, RANGE_WARM
from .shared import EventHandler, PickHandler, icon_for

AddHandler = Callable[[str], Awaitable[None]]

PICK_HINT = f"Pick at least {COMPARE_MIN} cities to compare (up to {COMPARE_MAX})."


class ComparisonDialog:
    def __init__(
        self,
        on_toggle: PickHandler,
        on_add: AddHandler | None,
        on_retry: PickHandler,
        on_refresh: EventHandler,
        on_close: EventHandler,
        on_dismiss: EventHandler | None = None,
    ):
        self._on_toggle, self._on_add, self._on_retry = on_toggle, on_add, on_retry
        self.chips = ft.Row(wrap=True, spacing=8, run_spacing=8)
        self.add_field = ft.TextField(
            hint_text="Add any city…",
            dense=True,
            expand=True,
            on_submit=self._submit,
            visible=on_add is not None,
        )
        self.add_button = ft.IconButton(
            icon=ft.Icons.ADD_LOCATION_ALT, tooltip="Add to comparison", on_click=self._submit,
            visible=on_add is not None,
        )
        self.adding = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False,
                                      semantics_label="Looking up city")
        self.message = ft.Text("", size=12, color=ft.Colors.ERROR, visible=False)
        self.hint = ft.Text(PICK_HINT, size=13, opacity=0.7)
        self.table_area = ft.Row([], scroll=ft.ScrollMode.AUTO, visible=False)
        self.refresh_button = ft.IconButton(
            icon=ft.Icons.REFRESH, tooltip="Refresh all cities", on_click=on_refresh
        )
        self.body = ft.Column(
            [
                ft.Text("Cities", size=12, opacity=0.6),
                self.chips,
                ft.Row([self.add_field, self.adding, self.add_button],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                self.message,
                ft.Divider(height=1),
                self.hint,
                self.table_area,
            ],
            tight=True,
            spacing=12,
            width=720,
        )
        self.control = ft.AlertDialog(
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.COMPARE_ARROWS),
                    ft.Text("Compare cities", expand=True),
                    self.refresh_button,
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=self.body,
            actions=[ft.TextButton("Done", on_click=on_close)],
            scrollable=True,
            on_dismiss=on_dismiss,  # closed by clicking outside / Esc
        )
        self.table: ft.DataTable | None = None

    def set_width(self, page_width: float | None) -> None:
        """Fit narrow windows; the table scrolls sideways when it is wider."""
        self.body.width = max(260, min(720, (page_width or 800) - 96))

    async def _submit(self, e: object) -> None:
        if self._on_add is not None:
            name = self.add_field.value or ""
            self.add_field.value = ""
            await self._on_add(name)

    # ---- Pieces ------------------------------------------------------------------
    def _chip(self, place: Place, selected: bool, can_add: bool) -> ft.Chip:
        async def on_select(e: object) -> None:
            await self._on_toggle(place)

        return ft.Chip(
            label=ft.Text(place.name),
            selected=selected,
            show_checkmark=True,
            on_select=on_select,
            disabled=not selected and not can_add,
            tooltip=place.full_label,
        )

    def _header(self, column: ComparisonColumn, place: Place) -> ft.Control:
        async def retry(e: object) -> None:
            await self._on_retry(place)

        status: list[ft.Control] = []
        if column.status is LoadStatus.LOADING:
            status.append(ft.ProgressRing(width=12, height=12, stroke_width=2))
        elif column.status is LoadStatus.ERROR:
            status.append(ft.Icon(ft.Icons.SYNC_PROBLEM, size=14, color=ft.Colors.ERROR,
                                  tooltip=column.message))
            if column.retryable:
                status.append(ft.IconButton(icon=ft.Icons.REFRESH, icon_size=14, on_click=retry,
                                            tooltip=f"Try {column.name} again"))
        return ft.Column(
            [
                ft.Row([ft.Icon(icon_for(column.icon), size=18, color=ft.Colors.PRIMARY,
                                visible=column.has_data),
                        ft.Text(column.name, weight=ft.FontWeight.W_600), *status],
                       spacing=4, tight=True,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Text(column.description or column.message, size=11, opacity=0.7,
                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, width=140),
            ],
            spacing=0,
            alignment=ft.MainAxisAlignment.CENTER,
        )

    @staticmethod
    def _value_cell(row: ComparisonRow, index: int) -> ft.DataCell:
        value = row.values[index]
        if index in row.highest:
            mark = ft.Icon(ft.Icons.ARROW_DROP_UP, size=18, color=RANGE_WARM)
            tip = f"Highest {row.label.lower()}"
        elif index in row.lowest:
            mark = ft.Icon(ft.Icons.ARROW_DROP_DOWN, size=18, color=RANGE_COOL)
            tip = f"Lowest {row.label.lower()}"
        else:
            return ft.DataCell(ft.Text(value))
        return ft.DataCell(
            ft.Row([ft.Text(value, weight=ft.FontWeight.W_600), mark], spacing=0, tight=True,
                   tooltip=tip)
        )

    def _build_table(self, table: ComparisonTable, places: tuple[Place, ...]) -> ft.DataTable:
        columns = [ft.DataColumn(ft.Text(""))]
        columns += [ft.DataColumn(self._header(c, p), numeric=True)
                    for c, p in zip(table.columns, places, strict=True)]
        columns.append(ft.DataColumn(ft.Text("Difference", size=12, opacity=0.7), numeric=True))
        rows = [
            ft.DataRow(
                cells=[ft.DataCell(ft.Text(row.label, opacity=0.8))]
                + [self._value_cell(row, i) for i in range(len(table.columns))]
                + [ft.DataCell(ft.Text(row.difference, size=12, opacity=0.7))]
            )
            for row in table.rows
        ]
        return ft.DataTable(
            columns=columns,
            rows=rows,
            column_spacing=24,
            heading_row_height=64,
            data_row_min_height=40,
            horizontal_lines=ft.BorderSide(0.5, ft.Colors.OUTLINE_VARIANT),
        )

    # ---- Update ------------------------------------------------------------------
    def update(
        self,
        candidates: tuple[Place, ...],
        selected: tuple[Place, ...],
        table: ComparisonTable,
        message: str | None,
        adding: bool,
    ) -> None:
        chosen = {p.key for p in selected}
        can_add = len(selected) < COMPARE_MAX
        # Selected cities first in their order, then the other candidates.
        ordered = list(selected) + [p for p in candidates if p.key not in chosen]
        self.chips.controls = [self._chip(p, p.key in chosen, can_add) for p in ordered]
        self.message.value = message or ""
        self.message.visible = bool(message)
        self.adding.visible = adding
        self.add_button.disabled = adding or not can_add
        self.add_field.disabled = not can_add
        ready = len(selected) >= COMPARE_MIN
        self.hint.visible = not ready
        self.refresh_button.disabled = not selected
        if ready:
            self.table = self._build_table(table, selected)
            self.table_area.controls = [self.table]
        else:
            self.table = None
            self.table_area.controls = []
        self.table_area.visible = ready
