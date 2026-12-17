"""Placeholder shown while the very first forecast loads: the shapes of the hero
card and the hourly strip, gently pulsing so it reads as "loading", not "empty"."""

from __future__ import annotations

import asyncio

import flet as ft

from ..theme import RADIUS_HERO, RADIUS_TILE, SPACE_M, TYPE_CAPTION

PULSE_SECONDS = 0.9
PULSE_LOW = 0.45
SKELETON_TEXT = "Loading the forecast…"


class LoadingSkeleton:
    def __init__(self) -> None:
        def bar(width: float | None, height: float, radius: float = 12) -> ft.Container:
            return ft.Container(width=width, height=height, border_radius=radius,
                                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST)

        hero = ft.Container(
            padding=26,
            border_radius=RADIUS_HERO,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            content=ft.Column(
                [
                    ft.Row([bar(36, 36, 18), ft.Column([bar(160, 18), bar(110, 12)], spacing=8)], spacing=12),
                    ft.Row([bar(150, 84, 20), bar(84, 84, 42)], spacing=16),
                    bar(140, 18),
                    ft.Row([bar(None, 76, RADIUS_TILE), bar(None, 76, RADIUS_TILE)], spacing=12),
                ],
                spacing=18,
            ),
        )
        for row in hero.content.controls[3:]:  # the two tiles share the width
            for tile in row.controls:
                tile.expand = True
        hours = ft.Row([bar(68, 120, RADIUS_TILE) for _ in range(8)], spacing=10, scroll=ft.ScrollMode.HIDDEN)
        self.body = ft.Column(
            [
                ft.Row([ft.ProgressRing(width=16, height=16, stroke_width=2),
                        ft.Text(SKELETON_TEXT, size=TYPE_CAPTION, color=ft.Colors.ON_SURFACE_VARIANT)],
                       spacing=8),
                hero,
                hours,
            ],
            spacing=SPACE_M,
            opacity=1,
            animate_opacity=int(PULSE_SECONDS * 1000),
        )
        self.control = ft.Semantics(label=SKELETON_TEXT, live_region=True, content=self.body, visible=False)

    async def pulse(self) -> None:
        """Fade the placeholders in and out while visible. Runs as a page task;
        it ends by itself once the skeleton is hidden (or isn't on a page)."""
        low = False
        while self.control.visible:
            low = not low
            self.body.opacity = PULSE_LOW if low else 1
            try:
                self.body.update()
            except (RuntimeError, AssertionError, AttributeError):
                return  # not mounted (tests, or the page is gone)
            await asyncio.sleep(PULSE_SECONDS)
        self.body.opacity = 1
