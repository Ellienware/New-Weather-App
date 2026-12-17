"""The grid of statistics tiles (feels like, UV, visibility, air quality…).

The number of columns follows the space available (2 on phones and in the desktop
side column, 3 on tablets); rows are rebuilt from the visible tiles so a hidden tile
(no air-quality data) never leaves a hole.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import flet as ft

from ..presentation.weather_view import WeatherView
from ..theme import RADIUS_PILL, RADIUS_TILE, SPACE_M, TYPE_CAPTION, TYPE_VALUE
from ..utils.formatter import DASH
from .shared import LevelChip, caption, hoverable, icon_for


@dataclass(frozen=True)
class Metric:
    """One tile in the details grid. Adding a metric = adding one line to METRICS."""

    key: str  # WeatherView field shown as the value
    icon: str  # ft.Icons name
    label: str
    level: str | None = None  # WeatherView field holding a UV/AQI category -> chip
    detail: Callable[[WeatherView], str] | None = None  # small line under the label
    shown_if: str | None = None  # WeatherView bool field; tile hidden when False


METRICS: tuple[Metric, ...] = (
    Metric("feels_like", "THERMOSTAT", "Feels like"),
    Metric("rain_chance", "UMBRELLA", "Rain chance"),
    Metric("sunrise", "WB_TWILIGHT", "Sunrise"),
    Metric("sunset", "NIGHTS_STAY", "Sunset"),
    Metric("uv_index", "WB_SUNNY", "UV index (max)", level="uv_level",
           detail=lambda v: "" if v.uv_now == DASH else f"Now {v.uv_now}"),
    Metric("pressure", "SPEED", "Pressure"),
    Metric("gusts", "AIR", "Wind gusts"),
    Metric("precipitation", "WATER_DROP", "Rain, last hour"),
    Metric("cloud_cover", "FILTER_DRAMA", "Cloud cover"),
    Metric("visibility", "VISIBILITY", "Visibility"),
    Metric("dew_point", "DEW_POINT", "Dew point"),
    Metric("aqi", "MASKS", "Air quality (US AQI)", level="aqi_level", shown_if="has_air_quality",
           detail=lambda v: f"PM2.5 {v.pm2_5} · PM10 {v.pm10}"),
)


class WeatherStatsGrid:
    COLUMNS = 2  # default; set_columns() changes it with the layout

    def __init__(self, metrics: tuple[Metric, ...] = METRICS):
        self.metrics = metrics
        self.columns = self.COLUMNS
        self.values: dict[str, ft.Text] = {}
        self.tiles: dict[str, ft.Container] = {}
        self.levels: dict[str, LevelChip] = {}
        self.details: dict[str, ft.Text] = {}
        for m in metrics:
            self._tile(m)
        self.control = ft.Column(spacing=SPACE_M)
        self._arrange()

    def _tile(self, m: Metric) -> ft.Container:
        value = ft.Text(size=TYPE_VALUE, weight=ft.FontWeight.W_600)
        self.values[m.key] = value
        badge = ft.Container(
            width=30, height=30, border_radius=RADIUS_PILL, alignment=ft.Alignment.CENTER,
            bgcolor=ft.Colors.PRIMARY_CONTAINER,
            content=ft.Icon(icon_for(m.icon), size=18, color=ft.Colors.ON_PRIMARY_CONTAINER),
        )
        top: list[ft.Control] = [badge, ft.Container(expand=True)]
        if m.level:
            chip = LevelChip()
            self.levels[m.key] = chip
            top.append(chip.control)
        # Every tile has the same skeleton (top row + value + label + a detail line,
        # empty if unused) so tiles side by side always line up.
        detail = ft.Text("", size=11, color=ft.Colors.ON_SURFACE_VARIANT)
        if m.detail:
            self.details[m.key] = detail
        tile = hoverable(ft.Container(
            expand=True,
            padding=ft.Padding.symmetric(horizontal=14, vertical=12),
            border_radius=RADIUS_TILE,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            tooltip=m.label,
            content=ft.Column(
                [
                    ft.Row(top, spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, height=30),
                    value,
                    caption(m.label, size=TYPE_CAPTION, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    detail,
                ],
                spacing=2,
            ),
        ))
        self.tiles[m.key] = tile
        return tile

    def _arrange(self) -> None:
        """Rows of `columns` visible tiles; the last row is padded with empty
        cells so its tiles keep the same width as the others."""
        visible = [self.tiles[m.key] for m in self.metrics if self.tiles[m.key].visible]
        rows: list[ft.Control] = []
        for i in range(0, len(visible), self.columns):
            cells: list[ft.Control] = list(visible[i:i + self.columns])
            cells += [ft.Container(expand=True) for _ in range(self.columns - len(cells))]
            rows.append(ft.Row(cells, spacing=SPACE_M, vertical_alignment=ft.CrossAxisAlignment.START))
        self.control.controls = rows

    def set_columns(self, columns: int) -> None:
        columns = max(1, columns)
        if columns != self.columns:
            self.columns = columns
            self._arrange()

    def update(self, v: WeatherView) -> None:
        for m in self.metrics:
            self.values[m.key].value = getattr(v, m.key)
            self.tiles[m.key].visible = getattr(v, m.shown_if) if m.shown_if else True
            if m.level:
                self.levels[m.key].update(getattr(v, m.level))
            if m.detail:
                self.details[m.key].value = m.detail(v)
        self._arrange()
