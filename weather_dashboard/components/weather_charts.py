"""Forecast charts: one chart at a time with a switcher, expandable to a large
dialog. Drawn with flet.canvas (part of Flet itself), so no chart library is
needed. What to draw comes ready-made from presentation/charts.py and where to
draw it from presentation/chart_geometry.py; this module only turns those into
canvas shapes and controls.

Each data point owns one slot of the plot. An invisible hover area over every
slot shows that point's tooltip (time and values), so tooltips work the same
with a mouse and with a long press on touch screens.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import flet as ft
import flet.canvas as cv

from ..presentation.chart_geometry import (
    Frame,
    bar_rect,
    label_indexes,
    line_points,
    make_frame,
    slot_width,
    x_center,
    y_for,
)
from ..presentation.charts import (
    CHART_LABELS,
    DEFAULT_CHART,
    Axis,
    ChartData,
    ChartKind,
    Series,
    SeriesStyle,
)
from ..theme import (
    CARD_BORDER,
    CARD_PADDING,
    CHART_FILL_ALPHA,
    CHART_GRID,
    CHART_HOVER,
    CHART_TEXT,
    RADIUS_CARD,
    RADIUS_TILE,
    chart_color,
)

CHART_HEIGHT = 210
EXPANDED_HEIGHT = 380
SECTION_PADDING = CARD_PADDING
DIALOG_MAX_WIDTH = 920
DIALOG_MARGIN = 48  # page edge to dialog, each side
DIALOG_PADDING = 24  # dialog edge to content, each side
DASH_PATTERN = [6, 4]
RANGE_RADIUS = 6

CHART_ICONS: dict[ChartKind, ft.IconData] = {
    ChartKind.TEMPERATURE: ft.Icons.THERMOSTAT_ROUNDED,
    ChartKind.FEELS_LIKE: ft.Icons.ACCESSIBILITY_NEW_ROUNDED,
    ChartKind.RAIN: ft.Icons.WATER_DROP_ROUNDED,
    ChartKind.WIND: ft.Icons.AIR_ROUNDED,
    ChartKind.DAILY: ft.Icons.CALENDAR_VIEW_WEEK_ROUNDED,
}
LOADING_TEXT = "Loading charts…"
UPDATING_TEXT = "Updating…"
STALE_TEXT = "Couldn't refresh: showing the last forecast"
NO_DATA_TEXT = "Charts will appear once a forecast has loaded."

SelectHandler = Callable[[ChartKind], Awaitable[None]]


# ---- Drawing (pure: ChartData + size -> shapes) -------------------------------------------
def _text(x: float, y: float, value: str, alignment: ft.Alignment, size: float = 11,
          bold: bool = False, color: str = CHART_TEXT) -> cv.Text:
    style = ft.TextStyle(size=size, color=color, weight=ft.FontWeight.W_600 if bold else None)
    return cv.Text(x=x, y=y, value=value, style=style, alignment=alignment)


def _stroke(color: str, width: float = 2.5, dashed: bool = False) -> ft.Paint:
    return ft.Paint(
        color=color, stroke_width=width, style=ft.PaintingStyle.STROKE, anti_alias=True,
        stroke_cap=ft.StrokeCap.ROUND, stroke_join=ft.StrokeJoin.ROUND,
        stroke_dash_pattern=DASH_PATTERN if dashed else None,
    )


def _fill(color: str) -> ft.Paint:
    return ft.Paint(color=color, style=ft.PaintingStyle.FILL, anti_alias=True)


def _grid(chart: ChartData, axis: Axis, frame: Frame) -> list[cv.Shape]:
    shapes: list[cv.Shape] = []
    for tick, label in zip(axis.ticks, axis.labels, strict=True):
        y = y_for(tick, axis, frame)
        shapes.append(cv.Line(frame.left, y, frame.width - frame.right, y, paint=_stroke(CHART_GRID, 1)))
        shapes.append(_text(frame.left - 6, y, label, ft.Alignment.CENTER_RIGHT, size=10))
    slot = slot_width(frame, chart.count)
    for index, day in chart.day_starts:  # midnight: a divider and the new day's name
        x = frame.left + index * slot
        shapes.append(cv.Line(x, frame.top, x, frame.plot_bottom, paint=_stroke(CHART_GRID, 1, dashed=True)))
        shapes.append(_text(x + 4, frame.top + 2, day, ft.Alignment.TOP_LEFT, size=10, bold=True))
    return shapes


def _x_labels(chart: ChartData, frame: Frame) -> list[cv.Shape]:
    hourly = chart.kind is not ChartKind.DAILY
    indexes = (label_indexes(chart.count, frame.plot_width) if hourly
               else label_indexes(chart.count, frame.plot_width, spacing=30, steps=(1, 2)))
    return [
        _text(x_center(frame, chart.count, i), frame.plot_bottom + 7, chart.x_labels[i],
              ft.Alignment.TOP_CENTER, size=10, bold=chart.x_labels[i] in ("Now", "Today"))
        for i in indexes
    ]


def _line(series: Series, axis: Axis, frame: Frame, dark: bool) -> list[cv.Shape]:
    color = chart_color(series.tone.value, dark)
    shapes: list[cv.Shape] = []
    for run in line_points(frame, axis, series.values):
        if len(run) == 1:  # a lone hour between gaps: a dot, not an invented line
            shapes.append(cv.Circle(run[0][0], run[0][1], 3, paint=_fill(color)))
            continue
        if series.style is SeriesStyle.AREA:
            area = [cv.Path.MoveTo(run[0][0], frame.plot_bottom)]
            area += [cv.Path.LineTo(x, y) for x, y in run]
            area += [cv.Path.LineTo(run[-1][0], frame.plot_bottom), cv.Path.Close()]
            gradient = ft.PaintLinearGradient(
                begin=(0, frame.top), end=(0, frame.plot_bottom),
                colors=[ft.Colors.with_opacity(CHART_FILL_ALPHA, color),
                        ft.Colors.with_opacity(0.0, color)],
            )
            shapes.append(cv.Path(area, paint=ft.Paint(gradient=gradient, style=ft.PaintingStyle.FILL)))
        path = [cv.Path.MoveTo(*run[0])] + [cv.Path.LineTo(x, y) for x, y in run[1:]]
        dashed = series.style is SeriesStyle.DASHED
        shapes.append(cv.Path(path, paint=_stroke(color, 2 if dashed else 2.5, dashed=dashed)))
    return shapes


def _bars(series: Series, axis: Axis, frame: Frame, dark: bool) -> list[cv.Shape]:
    paint = _fill(chart_color(series.tone.value, dark))
    count = len(series.values)
    shapes: list[cv.Shape] = []
    for i, value in enumerate(series.values):
        if value is not None:
            x, y, width, height = bar_rect(frame, axis, count, i, axis.low, value)
            shapes.append(cv.Rect(x, y, width, height, border_radius=3, paint=paint))
    return shapes


def _ranges(lows: Series, highs: Series, axis: Axis, frame: Frame, dark: bool) -> list[cv.Shape]:
    cool, warm = chart_color(lows.tone.value, dark), chart_color(highs.tone.value, dark)
    count = len(highs.values)
    shapes: list[cv.Shape] = []
    for i, (low, high) in enumerate(zip(lows.values, highs.values, strict=True)):
        if low is not None and high is not None:
            x, y, width, height = bar_rect(frame, axis, count, i, low, high)
            gradient = ft.PaintLinearGradient(begin=(0, y), end=(0, y + height), colors=[warm, cool])
            shapes.append(cv.Rect(x, y, width, height, border_radius=min(RANGE_RADIUS, width / 2),
                                  paint=ft.Paint(gradient=gradient, style=ft.PaintingStyle.FILL)))
        else:  # only one end known: mark it, without guessing the other
            for value, color in ((low, cool), (high, warm)):
                if value is not None:
                    shapes.append(cv.Circle(x_center(frame, count, i), y_for(value, axis, frame), 4,
                                            paint=_fill(color)))
    return shapes


def _data_labels(chart: ChartData, axis: Axis, frame: Frame, dark: bool) -> list[cv.Shape]:
    shapes: list[cv.Shape] = []
    marks_points = chart.kind not in (ChartKind.RAIN, ChartKind.DAILY)
    # Labels belong to the chart's main line (its area series), else its last series.
    main = next((s for s in chart.series if s.style is SeriesStyle.AREA), chart.series[-1])
    color = chart_color(main.tone.value, dark)
    for label in chart.data_labels:
        x = x_center(frame, chart.count, label.index)
        y = y_for(label.value, axis, frame)
        if marks_points:
            shapes.append(cv.Circle(x, y, 4, paint=_fill(color)))
        offset = -7 if label.above else 7
        alignment = ft.Alignment.BOTTOM_CENTER if label.above else ft.Alignment.TOP_CENTER
        shapes.append(_text(x, y + offset, label.text, alignment, size=11, bold=True,
                            color=ft.Colors.ON_SURFACE))
    return shapes


def chart_shapes(chart: ChartData, width: float, height: float, dark: bool = True) -> list[cv.Shape]:
    """Everything drawn for one chart at one size. Empty charts draw nothing."""
    axis = chart.axis
    if chart.is_empty or axis is None or chart.count == 0 or width <= 0:
        return []
    frame = make_frame(width, height)
    shapes = _grid(chart, axis, frame)
    ranges = [s for s in chart.series if s.style is SeriesStyle.RANGE]
    if len(ranges) == 2:
        shapes += _ranges(ranges[0], ranges[1], axis, frame, dark)
    for series in chart.series:
        if series.style is SeriesStyle.BAR:
            shapes += _bars(series, axis, frame, dark)
        elif series.style in (SeriesStyle.AREA, SeriesStyle.LINE, SeriesStyle.DASHED):
            shapes += _line(series, axis, frame, dark)
    shapes += _data_labels(chart, axis, frame, dark)
    shapes += _x_labels(chart, frame)
    return shapes


# ---- One chart on a canvas, with hover tooltips ----------------------------------------------
class ChartCanvas:
    def __init__(self, height: float) -> None:
        self.height = height
        self.width = 0.0
        self.dark = True
        self.chart: ChartData | None = None
        self.canvas = cv.Canvas(shapes=[], width=0, height=height)
        self.hits = ft.Row(spacing=0, left=0, top=0)
        self.control = ft.Stack([self.canvas, self.hits], width=0, height=height)

    @staticmethod
    async def _hover(e: ft.Event[ft.Container]) -> None:
        hovering = e.data in (True, "true")
        e.control.bgcolor = CHART_HOVER if hovering else None
        e.control.update()

    def _hit_area(self, tooltip: str, width: float, height: float) -> ft.Container:
        return ft.Container(width=width, height=height, tooltip=tooltip, on_hover=self._hover,
                            border_radius=6)

    def show(self, chart: ChartData | None, width: float | None = None, dark: bool | None = None) -> None:
        self.chart = chart
        if width is not None:
            self.width = max(0.0, width)
        if dark is not None:
            self.dark = dark
        self.draw()

    def draw(self) -> None:
        chart = self.chart
        self.canvas.width = self.control.width = self.width
        if chart is None or chart.is_empty:
            self.canvas.shapes, self.hits.controls = [], []
            return
        self.canvas.shapes = chart_shapes(chart, self.width, self.height, self.dark)
        frame = make_frame(self.width, self.height)
        slot = slot_width(frame, chart.count)
        self.hits.left, self.hits.top = frame.left, frame.top
        self.hits.controls = [self._hit_area(tip, slot, frame.plot_height + frame.bottom)
                              for tip in chart.tooltips]


# ---- Switcher + header + chart + states --------------------------------------------------------
class ChartView:
    """Chips to pick a chart, its title and one-line summary, a legend when
    there are several lines, then the chart or a loading/empty/error state."""

    def __init__(self, height: float, on_select: SelectHandler, trailing: ft.Control | None = None) -> None:
        self._on_select = on_select
        self.height = height
        self.selected = DEFAULT_CHART
        self.charts: dict[ChartKind, ChartData] = {}
        self.chips = ft.Row(
            [self._chip(kind) for kind in CHART_LABELS], spacing=6, run_spacing=6, wrap=True
        )
        self.title = ft.Text("Charts", size=16, weight=ft.FontWeight.W_600)
        self.subtitle = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.summary = ft.Text("", size=13, weight=ft.FontWeight.W_500)
        self.legend = ft.Row(spacing=14, visible=False)
        self.chart = ChartCanvas(height)
        self.state_icon = ft.Icon(ft.Icons.INSIGHTS_ROUNDED, size=28, color=ft.Colors.ON_SURFACE_VARIANT)
        self.state_ring = ft.ProgressRing(width=24, height=24, stroke_width=2.5, visible=False)
        self.state_text = ft.Text("", size=13, opacity=0.75, text_align=ft.TextAlign.CENTER)
        self.state_box = ft.Container(
            height=height,
            alignment=ft.Alignment.CENTER,
            border_radius=RADIUS_TILE,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            visible=False,
            content=ft.Column(
                [self.state_ring, self.state_icon, self.state_text],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=10,
                tight=True,
            ),
        )
        self.status = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT, visible=False)
        header = ft.Row(
            [ft.Column([self.title, self.subtitle], spacing=0, expand=True)]
            + ([trailing] if trailing else []),
            vertical_alignment=ft.CrossAxisAlignment.START,
        )
        self.control = ft.Column(
            [self.chips, header, self.summary, self.legend, self.chart.control, self.state_box, self.status],
            spacing=10,
        )

    def _chip(self, kind: ChartKind) -> ft.Chip:
        async def on_select(e: object) -> None:
            await self._on_select(kind)

        return ft.Chip(
            label=ft.Text(CHART_LABELS[kind], size=13),
            leading=ft.Icon(CHART_ICONS[kind], size=15),
            selected=kind is self.selected,
            show_checkmark=False,
            visual_density=ft.VisualDensity.COMPACT,
            padding=ft.Padding.symmetric(horizontal=2),
            tooltip=f"Show the {CHART_LABELS[kind].lower()} chart",
            on_select=on_select,
            data=kind,
        )

    def _legend(self, chart: ChartData, dark: bool) -> list[ft.Control]:
        items: list[ft.Control] = []
        for series in chart.legend:
            color = chart_color(series.tone.value, dark)
            if series.style is SeriesStyle.DASHED:  # two short dashes, like the line
                swatch: ft.Control = ft.Row(
                    [ft.Container(width=6, height=2.5, border_radius=1, bgcolor=color) for _ in range(2)],
                    spacing=3, tight=True,
                )
            else:
                swatch = ft.Container(width=16, height=3, border_radius=2, bgcolor=color)
            items.append(ft.Row([swatch, ft.Text(series.name, size=12, opacity=0.8)], spacing=6, tight=True))
        return items

    def _state(self, text: str, icon: ft.IconData | None = None, loading: bool = False) -> None:
        self.state_box.visible = True
        self.state_ring.visible = loading
        self.state_icon.visible = icon is not None
        if icon is not None:
            self.state_icon.icon = icon
        self.state_text.value = text
        self.chart.control.visible = False
        self.legend.visible = False
        self.summary.visible = False

    def update(self, charts: dict[ChartKind, ChartData], selected: ChartKind, *, width: float,
               dark: bool, loading: bool = False, error: str | None = None) -> None:
        """`charts` empty: no forecast yet (loading or error state). With charts,
        `loading`/`error` only add a small status line under the chart."""
        self.charts, self.selected = charts, selected
        for chip in self.chips.controls:
            chip.selected = chip.data is selected
        self.status.visible = False
        chart = charts.get(selected)
        if chart is None:
            self.title.value, self.subtitle.value = CHART_LABELS[selected], ""
            if loading:
                self._state(LOADING_TEXT, loading=True)
            elif error:
                self._state(error, ft.Icons.CLOUD_OFF)
            else:
                self._state(NO_DATA_TEXT, ft.Icons.INSIGHTS)
            self.chart.show(None, width, dark)
            return
        self.title.value, self.subtitle.value = chart.title, chart.subtitle
        if chart.is_empty:
            self._state(chart.empty_message or "", ft.Icons.INSIGHTS)
            self.chart.show(None, width, dark)
        else:
            self.state_box.visible = False
            self.chart.control.visible = True
            self.summary.visible = bool(chart.summary)
            self.summary.value = chart.summary
            self.legend.controls = self._legend(chart, dark)
            self.legend.visible = bool(self.legend.controls)
            self.chart.show(chart, width, dark)
        if loading or error:
            self.status.value = UPDATING_TEXT if loading else STALE_TEXT
            self.status.visible = True


class WeatherChartsPanel:
    """The charts section on the main screen, plus its full-size dialog."""

    def __init__(self, on_select: SelectHandler, on_expand: Callable[[object], Awaitable[None]],
                 on_close: Callable[[object], Awaitable[None]],
                 on_dismiss: Callable[[object], Awaitable[None]]) -> None:
        self.expand_button = ft.IconButton(
            icon=ft.Icons.OPEN_IN_FULL_ROUNDED, icon_size=18, tooltip="Expand chart", on_click=on_expand
        )
        self.view = ChartView(CHART_HEIGHT, on_select, trailing=self.expand_button)
        self.control = ft.Container(
            padding=SECTION_PADDING,
            border_radius=RADIUS_CARD,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border=ft.Border.all(1, CARD_BORDER),
            content=self.view.control,
            visible=False,
        )
        self.expanded = ChartView(EXPANDED_HEIGHT, on_select)
        self.dialog_body = ft.Container(content=self.expanded.control, width=DIALOG_MAX_WIDTH)
        self.dialog = ft.AlertDialog(
            title=ft.Text("Weather charts"),
            content=self.dialog_body,
            actions=[ft.TextButton("Done", on_click=on_close)],
            on_dismiss=on_dismiss,
            scrollable=True,
        )
        self.width = 0.0
        self.dialog_width = float(DIALOG_MAX_WIDTH)

    def set_width(self, panel_width: float | None, page_width: float | None) -> None:
        self.width = max(0.0, (panel_width or 0) - 2 * SECTION_PADDING)
        page = page_width or DIALOG_MAX_WIDTH + 2 * (DIALOG_MARGIN + DIALOG_PADDING)
        self.dialog_width = max(240.0, min(DIALOG_MAX_WIDTH, page - 2 * (DIALOG_MARGIN + DIALOG_PADDING)))
        self.dialog_body.width = self.dialog_width

    def update(self, charts: dict[ChartKind, ChartData], selected: ChartKind, *, dark: bool,
               loading: bool = False, error: str | None = None, visible: bool = True) -> None:
        self.control.visible = visible
        self.expand_button.disabled = not charts
        for view, width in ((self.view, self.width), (self.expanded, self.dialog_width)):
            view.update(charts, selected, width=width, dark=dark, loading=loading, error=error)
