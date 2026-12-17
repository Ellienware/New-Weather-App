"""Next-24-hours panel: tiles with a temperature line and rain-chance bars."""

from __future__ import annotations

import flet as ft
import flet.canvas as cv

from ..config import HOURS_SHOWN
from ..presentation.weather_view import HourView
from ..theme import (
    HOUR_TILE_GAP,
    HOUR_TILE_WIDTH,
    RADIUS_TILE,
    RAIN,
    RAIN_BAR_MAX,
    SPARK_HEIGHT,
    rain_bar_height,
    sparkline_points,
)
from ..utils.formatter import hours_title
from .shared import hoverable, icon_for, section, section_title


class HourlyForecastPanel:
    """Hourly tiles with a temperature line drawn above them and rain bars inside;
    both scroll together so each point sits over its hour."""

    def __init__(self) -> None:
        self.row = ft.Row(spacing=HOUR_TILE_GAP)  # the tiles (one per hour)
        self.chart = cv.Canvas(shapes=[], width=0, height=SPARK_HEIGHT, visible=False)
        self.scroller = ft.Row(
            [ft.Column([self.chart, self.row], spacing=4)], scroll=ft.ScrollMode.AUTO
        )
        self.title = section_title(hours_title(HOURS_SHOWN))
        self.control = section(self.title, self.scroller, "SCHEDULE")
        self.rain_color = RAIN  # a theme token: re-colours with the theme by itself

    def _tile(self, hour: HourView) -> ft.Container:
        rain_bar = ft.Container(
            width=6,
            height=rain_bar_height(hour.rain_value),
            border_radius=3,
            bgcolor=self.rain_color,
        )
        now = hour.time == "Now"
        return hoverable(ft.Container(
            width=HOUR_TILE_WIDTH,
            padding=ft.Padding.symmetric(horizontal=8, vertical=12),
            border_radius=RADIUS_TILE,
            # The current hour stands out by colour *and* by its "Now" label.
            bgcolor=ft.Colors.PRIMARY_CONTAINER if now else ft.Colors.SURFACE_CONTAINER_HIGH,
            border=ft.Border.all(1, ft.Colors.PRIMARY) if now else None,
            tooltip=f"{hour.time}: {hour.temp}, {hour.description}, {hour.rain} chance of rain",
            content=ft.Column(
                [
                    ft.Text(hour.time, size=12, weight=ft.FontWeight.W_600 if now else None,
                            color=ft.Colors.ON_PRIMARY_CONTAINER if now else ft.Colors.ON_SURFACE_VARIANT),
                    ft.Icon(icon_for(hour.icon), size=26, color=ft.Colors.PRIMARY,
                            semantics_label=hour.description),
                    ft.Text(hour.temp, size=17, weight=ft.FontWeight.W_600,
                            color=ft.Colors.ON_PRIMARY_CONTAINER if now else None),
                    ft.Container(height=RAIN_BAR_MAX, alignment=ft.Alignment.BOTTOM_CENTER, content=rain_bar),
                    ft.Row([ft.Icon(ft.Icons.WATER_DROP_ROUNDED, size=11, color=self.rain_color),
                            ft.Text(hour.rain, size=11, color=self.rain_color)],
                           spacing=2, tight=True, alignment=ft.MainAxisAlignment.CENTER),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=6,
            ),
        ))

    @staticmethod
    def chart_shapes(hours: tuple[HourView, ...]) -> list:
        points = sparkline_points([h.temp_value for h in hours])
        line = ft.Paint(
            color=ft.Colors.PRIMARY, stroke_width=2.5, style=ft.PaintingStyle.STROKE,
            stroke_cap=ft.StrokeCap.ROUND, stroke_join=ft.StrokeJoin.ROUND, anti_alias=True,
        )
        dot = ft.Paint(color=ft.Colors.PRIMARY, style=ft.PaintingStyle.FILL, anti_alias=True)
        elements, dots, previous = [], [], None
        for point in points:
            if point is not None:
                step = cv.Path.LineTo if previous is not None else cv.Path.MoveTo
                elements.append(step(*point))
                dots.append(cv.Circle(point[0], point[1], 3, paint=dot))
            previous = point
        return ([cv.Path(elements, paint=line)] if elements else []) + dots

    def update(self, hours: tuple[HourView, ...]) -> None:
        self.row.controls = [self._tile(h) for h in hours]
        known = sum(h.temp_value is not None for h in hours)
        self.chart.visible = known >= 2  # one point isn't a trend
        self.chart.shapes = self.chart_shapes(hours) if self.chart.visible else []
        self.chart.width = max(0, len(hours) * (HOUR_TILE_WIDTH + HOUR_TILE_GAP) - HOUR_TILE_GAP)
        self.title.value = hours_title(len(hours))
        self.control.visible = bool(hours)
