"""The hero card: place, temperature, conditions, humidity and wind.

Wide screens lay it out side by side (temperature left, highlight tiles right);
phones stack it compactly. Its gradient follows the weather and the theme: deep
colours with white text in the dark theme, soft pastels with dark ink in the light
one. Gradient changes animate smoothly.
"""

from __future__ import annotations

import math

import flet as ft

from ..presentation.weather_view import WeatherView
from ..theme import (
    HERO_ANIMATION_MS,
    RADIUS_HERO,
    RADIUS_PILL,
    RADIUS_TILE,
    TOUCH_TARGET,
    TYPE_BODY,
    TYPE_CAPTION,
    TYPE_DISPLAY,
    TYPE_DISPLAY_COMPACT,
    TYPE_TITLE,
    HeroStyle,
    hero_style,
    make_gradient,
)
from ..utils.formatter import DASH
from ..utils.weather_codes import palette_for_mood
from .shared import EventHandler, icon_for

HIGHLIGHT_WIDTH = 230  # the tiles column in the wide layout


class CurrentWeatherCard:
    def __init__(self, on_favorite: EventHandler | None = None):
        self._dark = True
        self._wide = False
        self._mood = "cloud"
        self.city = ft.Text(size=TYPE_TITLE, weight=ft.FontWeight.W_600, max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS)
        self.favorite = ft.IconButton(
            icon=ft.Icons.STAR_BORDER_ROUNDED,
            selected_icon=ft.Icons.STAR_ROUNDED,
            selected=False,
            on_click=on_favorite,
            visible=on_favorite is not None,
            tooltip="Add to favourites",
            width=TOUCH_TARGET,
            height=TOUCH_TARGET,
        )
        self.date = ft.Text(size=TYPE_CAPTION)
        self.pin = ft.Icon(ft.Icons.LOCATION_ON_ROUNDED, size=20)
        self.icon = ft.Icon(ft.Icons.CLOUD_ROUNDED, size=88)
        self.temp = ft.Text(size=TYPE_DISPLAY, weight=ft.FontWeight.W_200)
        self.cond = ft.Text(size=20, weight=ft.FontWeight.W_500)
        self.range = ft.Text(size=TYPE_BODY, weight=ft.FontWeight.W_500)
        self.feels = ft.Text(size=TYPE_BODY)
        self.humidity = ft.Text(size=20, weight=ft.FontWeight.W_600)
        self.wind = ft.Text(size=20, weight=ft.FontWeight.W_600)
        # Arrow points where the wind blows TO (the "from" direction + 180°).
        self.wind_arrow = ft.Icon(ft.Icons.NAVIGATION_ROUNDED, size=16, rotate=ft.Rotate(0), visible=False)
        self.wind_label = ft.Text("Wind", size=TYPE_CAPTION)
        self.humidity_label = ft.Text("Humidity", size=TYPE_CAPTION)
        self.updated = ft.Text(size=TYPE_CAPTION)
        self._updated_label = ""
        self.tile_icons = [ft.Icon(ft.Icons.WATER_DROP_ROUNDED, size=20),
                           ft.Icon(ft.Icons.AIR_ROUNDED, size=20)]
        # Shown when the data is the copy saved on this device (offline / start-up).
        self.cached_text = ft.Text("Saved forecast", size=TYPE_CAPTION, weight=ft.FontWeight.W_500)
        self.cached_icon = ft.Icon(ft.Icons.HISTORY_ROUNDED, size=14)
        self.cached = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=RADIUS_PILL,
            tooltip="Showing the last forecast saved on this device",
            content=ft.Row([self.cached_icon, self.cached_text], spacing=6, tight=True),
        )
        # Shown when the forecast is for the device's location (not a searched city).
        self.device_text = ft.Text("Your location", size=TYPE_CAPTION, weight=ft.FontWeight.W_500)
        self.device_icon = ft.Icon(ft.Icons.NEAR_ME_ROUNDED, size=14)
        self.device = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=RADIUS_PILL,
            tooltip="Weather for your current location (rounded to about 1 km, not saved)",
            content=ft.Row([self.device_icon, self.device_text], spacing=6, tight=True),
        )
        self.tiles = [
            self._tile(self.tile_icons[0], self.humidity, self.humidity_label),
            self._tile(self.tile_icons[1],
                       ft.Row([self.wind, self.wind_arrow], spacing=6,
                              vertical_alignment=ft.CrossAxisAlignment.CENTER),
                       self.wind_label),
        ]
        self.semantics = ft.Semantics(container=True, label="Current weather")
        # Weather effects (components/weather_scene.py) fill the card behind the
        # text; the dashboard puts them here with set_background().
        self.background = ft.Container(left=0, top=0, right=0, bottom=0)
        self.body = ft.Container(padding=26, content=self.semantics)
        self.control = ft.Container(
            visible=False,
            opacity=1,
            animate_opacity=350,
            animate=ft.Animation(HERO_ANIMATION_MS, ft.AnimationCurve.EASE_IN_OUT),
            border_radius=RADIUS_HERO,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,  # effects stay inside the rounded card
            content=ft.Stack([self.background, self.body]),
        )
        self._compose()
        self.set_dark(True)

    @staticmethod
    def _tile(icon: ft.Icon, value: ft.Control, label: ft.Text) -> ft.Container:
        return ft.Container(
            expand=True,
            padding=16,
            border_radius=RADIUS_TILE,
            content=ft.Column([icon, value, label], spacing=4),
        )

    # ---- Layout -----------------------------------------------------------------------------
    def _compose(self) -> None:
        header = ft.Row(
            [
                self.pin,
                ft.Column([self.city, self.date], spacing=2, expand=True),
                self.device,
                self.cached,
                self.favorite,
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        if self._wide:
            self.temp.size, self.icon.size = TYPE_DISPLAY, 96
            for tile in self.tiles:
                tile.expand, tile.width = False, HIGHLIGHT_WIDTH
            main = ft.Row(
                [
                    ft.Column(
                        [
                            ft.Row([self.temp, self.icon], spacing=16,
                                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
                            self.cond,
                            ft.Row([self.range, self.feels], spacing=16, wrap=True),
                        ],
                        spacing=6,
                        expand=True,
                    ),
                    ft.Column(self.tiles, spacing=12, width=HIGHLIGHT_WIDTH),
                ],
                spacing=24,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        else:
            self.temp.size, self.icon.size = TYPE_DISPLAY_COMPACT, 72
            for tile in self.tiles:
                tile.expand, tile.width = True, None
            main = ft.Column(
                [
                    ft.Row([self.temp, self.icon], spacing=12, alignment=ft.MainAxisAlignment.CENTER,
                           vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    self.cond,
                    ft.Row([self.range, self.feels], spacing=12, wrap=True,
                           alignment=ft.MainAxisAlignment.CENTER),
                    ft.Row(self.tiles, spacing=12),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
            )
        self.semantics.content = ft.Column([header, main, self.updated], spacing=18)

    def set_wide(self, wide: bool) -> None:
        """Side-by-side layout (tablets, desktops) or stacked (phones)."""
        if wide != self._wide:
            self._wide = wide
            self._compose()
        self.body.padding = 28 if wide else 22

    def set_background(self, control: ft.Control) -> None:
        self.background.content = control

    def set_motion(self, motion: bool) -> None:
        """Smooth colour changes, unless motion is reduced."""
        smooth = ft.Animation(HERO_ANIMATION_MS, ft.AnimationCurve.EASE_IN_OUT)
        self.control.animate = smooth if motion else None
        self.control.animate_opacity = 350 if motion else None

    def set_dark(self, dark: bool) -> None:
        """Re-colour for the theme: gradient, text, frosted tiles, shadow."""
        self._dark = dark
        style = hero_style(dark)
        self._apply(style)
        self.control.gradient = make_gradient(palette_for_mood(self._mood, dark))
        self.control.shadow = style.shadow

    def _apply(self, style: HeroStyle) -> None:
        for text in (self.city, self.temp, self.cond, self.humidity, self.wind, self.cached_text,
                     self.device_text):
            text.color = style.text
        for text in (self.date, self.range, self.feels, self.wind_label, self.humidity_label, self.updated):
            text.color = style.muted
        for icon in (self.pin, self.icon, self.cached_icon, self.device_icon):
            icon.color = style.text
        for icon in (*self.tile_icons, self.wind_arrow):
            icon.color = style.muted
        self.favorite.icon_color = self.favorite.selected_icon_color = style.text
        for tile in self.tiles:
            tile.bgcolor = style.tile
        self.cached.bgcolor = self.device.bgcolor = style.tile

    # ---- State --------------------------------------------------------------------------------
    def set_loading(self, loading: bool) -> None:
        self.control.opacity = 0.55 if loading else 1

    def set_favorite(self, is_favorite: bool, can_add: bool) -> None:
        self.favorite.selected = is_favorite
        self.favorite.disabled = not is_favorite and not can_add
        if is_favorite:
            self.favorite.tooltip = "Remove from favourites"
        elif can_add:
            self.favorite.tooltip = "Add to favourites"
        else:
            self.favorite.tooltip = "Favourites are full — remove one first"

    def set_device_location(self, on_device: bool) -> None:
        self.device.visible = on_device
        self.pin.icon = ft.Icons.NEAR_ME_ROUNDED if on_device else ft.Icons.LOCATION_ON_ROUNDED

    def set_cached(self, cached: bool) -> None:
        self.cached.visible = cached

    def set_freshness(self, ago: str) -> None:
        """'Updated 10:45 · local time · 3 min ago' (ticks without new data)."""
        self.updated.value = f"{self._updated_label} · {ago}" if ago else self._updated_label

    def update(self, v: WeatherView) -> None:
        self.city.value = v.full_city or v.city
        self.date.value = v.date_label
        self.icon.icon = icon_for(v.icon)
        self.icon.tooltip = v.description
        self.icon.semantics_label = v.description
        self.temp.value = v.temp
        self.cond.value = v.description
        self.range.value = (
            "" if v.today_max == DASH and v.today_min == DASH else f"H {v.today_max}   L {v.today_min}"
        )
        self.feels.value = "" if v.feels_like == DASH else f"Feels like {v.feels_like}"
        self.humidity.value = v.humidity
        self.wind.value = v.wind
        has_direction = v.wind_degrees is not None
        self.wind_arrow.visible = has_direction
        if has_direction:
            self.wind_arrow.rotate = ft.Rotate(math.radians((v.wind_degrees + 180) % 360))
            self.wind_arrow.semantics_label = f"Wind from the {v.wind_direction}"
            self.wind_arrow.tooltip = f"From the {v.wind_direction}"
        self.wind_label.value = f"Wind · {v.wind_direction}" if has_direction else "Wind"
        self._updated_label = v.updated_label
        self.updated.value = v.updated_label
        self._mood = v.mood
        self.control.gradient = make_gradient(palette_for_mood(v.mood, self._dark))
        self.semantics.label = (
            f"Current weather in {self.city.value}: {v.temp}, {v.description}. "
            f"High {v.today_max}, low {v.today_min}. Humidity {v.humidity}, wind {v.wind}."
        )
        self.control.visible = True
