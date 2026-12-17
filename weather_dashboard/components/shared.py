"""Building blocks shared by the components: icons, cards, section headers, hover
feedback and severity chips. Colours come from theme tokens only."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import flet as ft

from ..models import Place
from ..theme import (
    ANIMATION_MS,
    CARD_BORDER,
    CARD_PADDING,
    HOVER_TINT,
    LEVEL_COLORS,
    RADIUS_CARD,
    RADIUS_PILL,
    SPACE_M,
    TYPE_CAPTION,
    TYPE_SECTION,
    card_shadow,
)

# Flet event handler (receives the event; async).
EventHandler = Callable[[Any], Awaitable[None]]
# Something a chip or suggestion can open: a city name (searched) or an exact place.
PickItem = str | Place
PickHandler = Callable[[Any], Awaitable[None]]  # called with a PickItem


def icon_for(name: str) -> ft.IconData:
    """Data layers store icon names as strings ("WB_SUNNY"); this returns the
    rounded Material variant when there is one, for a softer, consistent set."""
    return getattr(ft.Icons, f"{name}_ROUNDED", None) or getattr(ft.Icons, name, ft.Icons.CLOUD_ROUNDED)


def section_title(text: str = "") -> ft.Text:
    return ft.Text(text, size=TYPE_SECTION, weight=ft.FontWeight.W_600)


def section_header(title: ft.Text, icon: str | None = None, *trailing: ft.Control) -> ft.Row:
    """A card heading: optional icon, the title, then any actions on the right."""
    lead: list[ft.Control] = []
    if icon:
        lead.append(ft.Icon(icon_for(icon), size=18, color=ft.Colors.PRIMARY))
    return ft.Row(
        [*lead, ft.Container(title, expand=True), *trailing],
        spacing=8,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def card(content: ft.Control, padding: float = CARD_PADDING, **kwargs: Any) -> ft.Container:
    """The standard card: rounded, themed surface with a hairline border. The
    light-theme shadow is added by `style_card` when the theme is known."""
    return ft.Container(
        content=content,
        padding=padding,
        border_radius=RADIUS_CARD,
        bgcolor=ft.Colors.SURFACE_CONTAINER,
        border=ft.Border.all(1, CARD_BORDER),
        animate=ft.Animation(ANIMATION_MS, ft.AnimationCurve.EASE_OUT),
        **kwargs,
    )


def style_card(container: ft.Container, dark: bool) -> None:
    container.shadow = card_shadow(dark)


def section(title: ft.Text, content: ft.Control, icon: str | None = None,
            *trailing: ft.Control) -> ft.Container:
    """Card with a heading. Pass the Text so the owner can update it later."""
    return card(ft.Column([section_header(title, icon, *trailing), content], spacing=SPACE_M))


HOVER_KEY = "hover"  # container.data[HOVER_KEY] = (normal background, hover background)


async def _hover(e: Any) -> None:
    """Desktop hover feedback: a soft tint while the pointer is over the control."""
    control = e.control
    normal, hovered = control.data[HOVER_KEY]
    control.bgcolor = hovered if e.data in (True, "true") else normal
    control.update()


def hoverable(container: ft.Container) -> ft.Container:
    """Give a container a hover state. A plain container gets a soft tint; one
    with a background steps up to the next surface shade."""
    normal = container.bgcolor
    hovered = HOVER_TINT if normal is None else ft.Colors.SURFACE_CONTAINER_HIGHEST
    container.data = {**(container.data if isinstance(container.data, dict) else {}),
                      HOVER_KEY: (normal, hovered)}
    container.on_hover = _hover
    container.animate = container.animate or ft.Animation(ANIMATION_MS, ft.AnimationCurve.EASE_OUT)
    return container


def caption(text: str = "", **kwargs: Any) -> ft.Text:
    """Secondary text: small, in the muted on-surface colour (readable in both themes)."""
    kwargs.setdefault("size", TYPE_CAPTION)
    kwargs.setdefault("color", ft.Colors.ON_SURFACE_VARIANT)
    return ft.Text(text, **kwargs)


class LevelChip:
    """Small coloured pill for a UV / air-quality category ("High", "Good"…). The
    category is always written out, so it never relies on colour alone."""

    def __init__(self) -> None:
        self.text = ft.Text(size=11, weight=ft.FontWeight.W_600)
        self.control = ft.Container(
            content=self.text,
            padding=ft.Padding.symmetric(horizontal=8, vertical=2),
            border_radius=RADIUS_PILL,
            visible=False,
        )

    def update(self, label: str | None) -> None:
        colours = LEVEL_COLORS.get(label or "")
        self.control.visible = colours is not None
        if colours:
            self.control.bgcolor, self.text.color = colours
            self.text.value = label
            self.control.tooltip = label
