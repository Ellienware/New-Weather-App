"""The air-quality section: the US AQI with its category and guidance, a scale,
each pollutant with its own sub-index, the next 24 hours, pollen (Europe), and
an explanation of the standard and the units. Categories are always written out,
never shown by colour alone."""

from __future__ import annotations

import flet as ft

from ..models import LoadStatus
from ..presentation.air_quality import CATEGORIES, AirQualityView, PollutantView
from ..theme import LEVEL_COLORS, RADIUS_PILL, RADIUS_TILE, SPACE_M, SPACE_S, TYPE_CAPTION
from ..utils.formatter import DASH
from .shared import LevelChip, caption, hoverable, section, section_title

LOADING_TEXT = "Loading air quality…"
UNAVAILABLE_TEXT = ("Air quality isn't available for this place right now. "
                    "It will be checked again with the next refresh.")
SCALE_HEIGHT = 10
SCALE_LABELS = ("0", "50", "100", "150", "200", "300", "500")


class AirQualityPanel:
    COLUMNS = 3

    def __init__(self) -> None:
        self.columns = self.COLUMNS
        self.view: AirQualityView | None = None
        self.title = section_title("Air quality")
        self.standard = ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=3),
            border_radius=RADIUS_PILL,
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            content=ft.Text("US AQI · EPA", size=11, weight=ft.FontWeight.W_600,
                            color=ft.Colors.ON_SECONDARY_CONTAINER),
        )
        # Headline: number, category, main pollutant, time.
        self.aqi = ft.Text(DASH, size=44, weight=ft.FontWeight.W_300)
        self.level = LevelChip()
        self.main = caption("")
        self.updated = caption("", size=11)
        # The scale: six category segments and a marker.
        self.marker = ft.Container(width=14, height=14, border_radius=7, bgcolor=ft.Colors.ON_SURFACE,
                                   border=ft.Border.all(2, ft.Colors.SURFACE_CONTAINER))
        self.marker_box = ft.Container(left=0, right=0, top=0, height=14, alignment=ft.Alignment(-1, 0),
                                       content=self.marker, visible=False)
        segments = [
            ft.Container(expand=True, height=SCALE_HEIGHT, bgcolor=LEVEL_COLORS[name][0],
                         tooltip=f"{name}: {low}–{high}")
            for name, low, high in CATEGORIES
        ]
        self.scale = ft.Column(
            [
                ft.Stack(
                    [
                        ft.Container(
                            left=0, right=0, top=2, height=SCALE_HEIGHT, border_radius=SCALE_HEIGHT / 2,
                            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                            content=ft.Row(segments, spacing=2),
                        ),
                        self.marker_box,
                    ],
                    height=14,
                ),
                ft.Row([caption(label, size=10) for label in SCALE_LABELS],
                       alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ],
            spacing=4,
        )
        self.summary = ft.Text("", size=14, weight=ft.FontWeight.W_500)
        self.advice = ft.Text("", size=13)
        self.disclaimer = caption("", size=11, italic=True)
        self.guidance = ft.Container(
            padding=12, border_radius=RADIUS_TILE, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            content=ft.Row(
                [ft.Icon(ft.Icons.HEALTH_AND_SAFETY_ROUNDED, color=ft.Colors.PRIMARY, size=22),
                 ft.Column([self.summary, self.advice, self.disclaimer], spacing=4, expand=True)],
                spacing=SPACE_M, vertical_alignment=ft.CrossAxisAlignment.START,
            ),
        )
        self.grid = ft.Column(spacing=SPACE_S)
        self.tiles: dict[str, ft.Container] = {}
        self.outlook = ft.Row([ft.Icon(ft.Icons.SCHEDULE_ROUNDED, size=16, color=ft.Colors.PRIMARY),
                               caption("", expand=True)], spacing=6)
        self.pollen = ft.Row(wrap=True, spacing=6, run_spacing=6)
        self.pollen_note = caption("")
        self.missing = caption("", size=11)
        self.about = ft.ExpansionTile(
            title=ft.Text("About these measurements", size=13, weight=ft.FontWeight.W_500),
            leading=ft.Icon(ft.Icons.INFO_OUTLINE_ROUNDED, size=18),
            controls=[],
            tile_padding=ft.Padding.symmetric(horizontal=4),
            maintain_state=True,
        )
        self.body = ft.Column(
            [
                ft.Row(
                    [self.aqi,
                     ft.Column([self.level.control, self.main, self.updated], spacing=3, expand=True)],
                    spacing=SPACE_M, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                self.scale,
                self.guidance,
                self.grid,
                self.outlook,
                ft.Column([ft.Row([ft.Icon(ft.Icons.LOCAL_FLORIST_ROUNDED, size=16, color=ft.Colors.PRIMARY),
                                   ft.Text("Pollen", size=13, weight=ft.FontWeight.W_500)], spacing=6),
                           self.pollen, self.pollen_note], spacing=6),
                self.missing,
                self.about,
            ],
            spacing=SPACE_M,
        )
        self.state_ring = ft.ProgressRing(width=18, height=18, stroke_width=2)
        self.state_text = caption("")
        self.state = ft.Row([self.state_ring, self.state_text], spacing=10, visible=False)
        content = ft.Column([self.state, self.body], spacing=0)
        self.control = section(self.title, content, "AIR", self.standard)
        self.control.visible = False
        self.standard.tooltip = ""

    # ---- Pieces ------------------------------------------------------------------------------
    def _tile(self, p: PollutantView) -> ft.Container:
        chip = LevelChip()
        chip.update(p.category if p.category != DASH else None)
        value = ft.Row(
            [ft.Text(p.value, size=20, weight=ft.FontWeight.W_600), caption(p.unit, size=11)],
            spacing=4, vertical_alignment=ft.CrossAxisAlignment.END, tight=True,
        )
        index = caption(f"AQI {p.index}" if p.index != DASH else "Not available here", size=11)
        tile = hoverable(ft.Container(
            expand=True,
            padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            border_radius=RADIUS_TILE,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            tooltip=p.about,
            opacity=1 if p.available else 0.7,
            content=ft.Column(
                [
                    ft.Row([ft.Text(p.label, size=13, weight=ft.FontWeight.W_700),
                            caption(p.name, size=11, expand=True, max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS)], spacing=6),
                    value,
                    ft.Row([index, chip.control], spacing=6, wrap=True),
                ],
                spacing=4,
            ),
        ))
        self.tiles[p.key] = tile
        return tile

    def _arrange(self) -> None:
        tiles = [self._tile(p) for p in (self.view.pollutants if self.view else ())]
        rows: list[ft.Control] = []
        for i in range(0, len(tiles), self.columns):
            cells: list[ft.Control] = list(tiles[i:i + self.columns])
            cells += [ft.Container(expand=True) for _ in range(self.columns - len(cells))]
            rows.append(ft.Row(cells, spacing=SPACE_S, vertical_alignment=ft.CrossAxisAlignment.START))
        self.grid.controls = rows

    def set_columns(self, columns: int) -> None:
        columns = max(1, columns)
        if columns != self.columns:
            self.columns = columns
            self._arrange()

    def _about(self, view: AirQualityView) -> list[ft.Control]:
        lines = [view.standard_note, view.unit_note, *(p.about for p in view.pollutants)]
        return [ft.Container(caption(line, size=12), padding=ft.Padding.only(left=8, right=8, bottom=6))
                for line in lines]

    # ---- Update -------------------------------------------------------------------------------
    def update(self, view: AirQualityView | None, status: LoadStatus) -> None:
        """`status`: IDLE hides the section; LOADING / ERROR without a reading show
        a one-line state; otherwise the reading."""
        self.view = view
        shown = view is not None and view.available
        self.control.visible = status != LoadStatus.IDLE or shown
        self.state.visible = not shown
        self.body.visible = shown
        self.state_ring.visible = status == LoadStatus.LOADING
        self.state_text.value = LOADING_TEXT if status == LoadStatus.LOADING else UNAVAILABLE_TEXT
        if not shown or view is None:
            return
        self.standard.tooltip = view.standard_note
        self.aqi.value = view.aqi
        self.aqi.semantics_label = f"US AQI {view.aqi}, {view.category}"
        self.level.update(view.category if view.category != DASH else None)
        self.main.value = f"Main pollutant: {view.main_pollutant}" if view.main_pollutant else ""
        self.main.visible = bool(view.main_pollutant)
        self.updated.value = view.updated
        position = view.scale_position
        self.marker_box.visible = position is not None
        if position is not None:
            self.marker_box.alignment = ft.Alignment(round(position * 2 - 1, 4), 0)
            self.marker.tooltip = f"{view.aqi} · {view.category}"
        self.guidance.visible = bool(view.summary)
        self.summary.value = view.summary
        self.advice.value = view.advice
        self.disclaimer.value = view.disclaimer
        self._arrange()
        self.outlook.visible = bool(view.outlook)
        self.outlook.controls[1].value = view.outlook
        self.pollen.controls = [
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=10, vertical=4), border_radius=RADIUS_PILL,
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                content=ft.Text(f"{p.name} · {p.value}", size=TYPE_CAPTION),
            )
            for p in view.pollen
        ]
        self.pollen.visible = bool(view.pollen)
        self.pollen_note.value = view.pollen_note
        self.pollen_note.visible = bool(view.pollen_note)
        self.missing.value = view.missing_note
        self.missing.visible = bool(view.missing_note)
        self.about.controls = self._about(view)
