"""Multi-day panel: min–max bars on a shared scale; tap a day for its details."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from ..config import FORECAST_DAYS
from ..presentation.weather_view import DayView
from ..theme import (
    CARD_PADDING,
    LEVEL_COLORS,
    RADIUS_TILE,
    RAIN,
    RANGE_BAR_WIDTH,
    RANGE_COOL,
    RANGE_WARM,
    range_bar,
)
from ..utils.formatter import days_title
from .shared import LevelChip, hoverable, icon_for, section, section_title

# Fixed parts of a day row (px): day name, icon, rain, low, high, chevron, gaps and
# the row's own padding. The range bar takes what is left, within these limits.
DAY_W, ICON_W, RAIN_W, TEMP_W, CHEVRON_W, GAP, ROW_PAD = 44, 22, 46, 30, 16, 6, 8
ROW_FIXED = DAY_W + ICON_W + RAIN_W + 2 * TEMP_W + CHEVRON_W + 7 * GAP + 2 * ROW_PAD
BAR_MIN, BAR_MAX = 40, 170


def row_plan(card_width: float | None) -> tuple[float, bool]:
    """(range bar width, show the rain column) so a row fits the card exactly.
    On the narrowest phones the rain figure moves into the day's details."""
    if not card_width:
        return RANGE_BAR_WIDTH, True
    inner = card_width - 2 * CARD_PADDING
    show_rain = inner - ROW_FIXED >= BAR_MIN
    room = inner - ROW_FIXED + (0 if show_rain else RAIN_W + GAP)
    return max(BAR_MIN, min(BAR_MAX, room)), show_rain


class DailyForecastPanel:
    """One row per day with a min–max bar on a shared weekly scale. Tapping a row
    opens its details (sunrise/sunset, UV, rain total, wind, daylight)."""

    def __init__(self, on_change: Callable[[], None] | None = None):
        self._on_change = on_change or (lambda: None)
        self.column = ft.Column(spacing=0)
        self.title = section_title(days_title(FORECAST_DAYS))
        self.control = section(self.title, self.column, "CALENDAR_MONTH")
        self.bar_width = RANGE_BAR_WIDTH
        self.show_rain = True
        self.days: tuple[DayView, ...] = ()
        self.expanded: int | None = None
        self.panels: list[ft.Container] = []
        self.chevrons: list[ft.Icon] = []
        self.rain_color = RAIN  # a theme token: re-colours with the theme by itself

    def _range_bar(self, day: DayView, week_lo, week_hi) -> ft.Control:
        width = self.bar_width
        track = ft.Container(
            width=width, height=6, border_radius=3,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        )
        segment = range_bar(day.min_value, day.max_value, week_lo, week_hi, width)
        controls: list[ft.Control] = [track]
        if segment is not None:
            left, length = segment
            controls.append(
                ft.Container(
                    left=left, top=0, width=length, height=6, border_radius=3,
                    gradient=ft.LinearGradient(
                        begin=ft.Alignment.CENTER_LEFT, end=ft.Alignment.CENTER_RIGHT,
                        colors=[RANGE_COOL, RANGE_WARM],
                    ),
                )
            )
        return ft.Stack(controls, width=width, height=6)

    @staticmethod
    def _fact(icon: str, label: str, value: str, chip: str | None = None) -> ft.Control:
        parts: list[ft.Control] = [ft.Text(value, size=14, weight=ft.FontWeight.W_600)]
        if chip and chip in LEVEL_COLORS:
            level = LevelChip()
            level.update(chip)
            parts.append(level.control)
        return ft.Container(
            width=128,
            content=ft.Row(
                [
                    ft.Icon(icon_for(icon), size=18, color=ft.Colors.PRIMARY),
                    ft.Column(
                        [ft.Row(parts, spacing=6, wrap=True),
                         ft.Text(label, size=11, color=ft.Colors.ON_SURFACE_VARIANT)],
                        spacing=0,
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
        )

    def _panel(self, day: DayView) -> ft.Container:
        return ft.Container(
            visible=False,
            padding=ft.Padding.only(left=4, top=4, bottom=8),
            content=ft.Row(
                [
                    self._fact("UMBRELLA", "Rain chance", day.rain),
                    self._fact("WB_TWILIGHT", "Sunrise", day.sunrise),
                    self._fact("NIGHTS_STAY", "Sunset", day.sunset),
                    self._fact("WB_SUNNY", "UV max", day.uv, chip=day.uv_level),
                    self._fact("WATER_DROP", "Rain total", day.precipitation),
                    self._fact("AIR", "Max wind", day.wind_max),
                    self._fact("SCHEDULE", "Daylight", day.daylight),
                ],
                wrap=True,
                spacing=12,
                run_spacing=10,
            ),
        )

    def _row(self, i: int, day: DayView, week_lo, week_hi) -> ft.Container:
        chevron = ft.Icon(ft.Icons.EXPAND_MORE_ROUNDED, size=CHEVRON_W, color=ft.Colors.ON_SURFACE_VARIANT)
        panel = self._panel(day)
        self.chevrons.append(chevron)
        self.panels.append(panel)

        async def on_click(e: object) -> None:
            self.toggle(i)

        return hoverable(ft.Container(
            padding=ft.Padding.symmetric(horizontal=ROW_PAD, vertical=10),
            border_radius=RADIUS_TILE,
            ink=True,
            on_click=on_click,
            tooltip=f"{day.day}: {day.description}. Tap for details",
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(day.day, width=DAY_W, weight=ft.FontWeight.W_600, max_lines=1),
                            ft.Icon(icon_for(day.icon), size=ICON_W, color=ft.Colors.PRIMARY,
                                    semantics_label=day.description),
                            ft.Row([ft.Icon(ft.Icons.WATER_DROP_ROUNDED, size=12, color=self.rain_color),
                                    ft.Text(day.rain, size=12, color=self.rain_color)],
                                   spacing=2, tight=True, width=RAIN_W, visible=self.show_rain),
                            ft.Container(expand=True),
                            ft.Text(day.min, color=ft.Colors.ON_SURFACE_VARIANT, width=TEMP_W,
                                    text_align=ft.TextAlign.RIGHT),
                            self._range_bar(day, week_lo, week_hi),
                            ft.Text(day.max, weight=ft.FontWeight.BOLD, width=TEMP_W),
                            ft.Container(chevron, width=CHEVRON_W),
                        ],
                        spacing=GAP,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    panel,
                ],
                spacing=6,
            ),
        ))

    def set_width(self, card_width: float | None) -> None:
        """Fit the rows to the card; redraws only if the bar width changes."""
        width, show_rain = row_plan(card_width)
        if (width, show_rain) != (self.bar_width, self.show_rain):
            self.bar_width, self.show_rain = width, show_rain
            if self.days:
                self.update(self.days)

    def _show_expanded(self) -> None:
        for i, (panel, chevron) in enumerate(zip(self.panels, self.chevrons, strict=True)):
            panel.visible = i == self.expanded
            open_ = i == self.expanded
            chevron.icon = ft.Icons.EXPAND_LESS_ROUNDED if open_ else ft.Icons.EXPAND_MORE_ROUNDED

    def toggle(self, index: int) -> None:
        """Open one day's details (closing any other); tap again to close."""
        self.expanded = None if self.expanded == index else index
        self._show_expanded()
        self._on_change()

    def update(self, days: tuple[DayView, ...]) -> None:
        lows = [d.min_value for d in days if d.min_value is not None]
        highs = [d.max_value for d in days if d.max_value is not None]
        week_lo = min(lows + highs) if lows or highs else None
        week_hi = max(lows + highs) if lows or highs else None
        self.panels, self.chevrons = [], []
        controls: list[ft.Control] = []
        for i, day in enumerate(days):
            if i:
                controls.append(ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT))
            controls.append(self._row(i, day, week_lo, week_hi))
        self.column.controls = controls
        # Keep the same day open across refreshes / unit toggles while it exists.
        if self.expanded is not None and self.expanded >= len(days):
            self.expanded = None
        self._show_expanded()
        self.days = days
        self.title.value = days_title(len(days))
        self.control.visible = bool(days)
