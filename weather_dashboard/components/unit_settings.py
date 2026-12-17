"""The "Units" settings dialog: one choice per kind of measurement, plus presets.

Every choice is applied immediately (the dashboard behind the dialog updates as
you tap), so "Done" only closes the dialog.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from enum import Enum

import flet as ft

from ..utils.unit_converter import (
    IMPERIAL_UNITS,
    METRIC_UNITS,
    DistanceUnit,
    PrecipitationUnit,
    PressureUnit,
    TemperatureUnit,
    UnitSettings,
    WindSpeedUnit,
    symbol,
)
from .shared import EventHandler, icon_for

UnitChangeHandler = Callable[[str, str], Awaitable[None]]  # (measurement, unit value)
PresetHandler = Callable[[UnitSettings], Awaitable[None]]


@dataclass(frozen=True)
class UnitChoice:
    measurement: str  # UnitSettings field name
    label: str
    icon: str  # ft.Icons name
    units: tuple[tuple[Enum, str], ...]  # (unit, full name for the tooltip)


UNIT_CHOICES: tuple[UnitChoice, ...] = (
    UnitChoice("temperature", "Temperature", "THERMOSTAT", (
        (TemperatureUnit.CELSIUS, "Celsius"),
        (TemperatureUnit.FAHRENHEIT, "Fahrenheit"),
    )),
    UnitChoice("wind_speed", "Wind speed", "AIR", (
        (WindSpeedUnit.KMH, "Kilometres per hour"),
        (WindSpeedUnit.MPH, "Miles per hour"),
        (WindSpeedUnit.MS, "Metres per second"),
    )),
    UnitChoice("precipitation", "Rainfall", "WATER_DROP", (
        (PrecipitationUnit.MM, "Millimetres"),
        (PrecipitationUnit.INCH, "Inches"),
    )),
    UnitChoice("pressure", "Pressure", "SPEED", (
        (PressureUnit.HPA, "Hectopascals"),
        (PressureUnit.INHG, "Inches of mercury"),
    )),
    UnitChoice("distance", "Visibility", "VISIBILITY", (
        (DistanceUnit.KM, "Kilometres"),
        (DistanceUnit.MILE, "Miles"),
    )),
)


def preset_summary(units: UnitSettings) -> str:
    """'°F, mph, in, inHg, mi': the symbols a settings object stands for."""
    return ", ".join(symbol(getattr(units, choice.measurement)) for choice in UNIT_CHOICES)


class UnitSettingsDialog:
    def __init__(self, on_change: UnitChangeHandler, on_preset: PresetHandler, on_close: EventHandler,
                 extras: Sequence[ft.Control] = ()):
        """`extras`: more settings sections shown under the units (location, visuals)."""
        self._on_change = on_change
        self._on_preset = on_preset
        self.buttons: dict[str, ft.SegmentedButton] = {}
        rows: list[ft.Control] = [self._row(choice) for choice in UNIT_CHOICES]
        self.metric_button = self._preset_button("Metric", METRIC_UNITS)
        self.imperial_button = self._preset_button("Imperial", IMPERIAL_UNITS)
        rows.append(
            ft.Row(
                [
                    ft.Text("Presets", size=12, opacity=0.6, expand=True),
                    self.metric_button,
                    self.imperial_button,
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        )
        for extra in extras:
            rows += [ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT), extra]
        self.control = ft.AlertDialog(
            title=ft.Text("Settings"),
            content=ft.Column(rows, tight=True, spacing=16, width=360),
            actions=[ft.TextButton("Done", on_click=on_close)],
            scrollable=True,
        )

    def _row(self, choice: UnitChoice) -> ft.Control:
        async def on_change(e: ft.Event[ft.SegmentedButton]) -> None:
            selected = e.control.selected
            if selected:  # always one, but never trust an empty selection
                await self._on_change(choice.measurement, selected[0])

        button = ft.SegmentedButton(
            segments=[
                ft.Segment(value=unit.value, label=ft.Text(symbol(unit)), tooltip=f"{name} ({symbol(unit)})")
                for unit, name in choice.units
            ],
            selected=[choice.units[0][0].value],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            on_change=on_change,
        )
        self.buttons[choice.measurement] = button
        return ft.Column(
            [
                ft.Row(
                    [ft.Icon(icon_for(choice.icon), size=18, color=ft.Colors.PRIMARY),
                     ft.Text(choice.label, weight=ft.FontWeight.W_500)],
                    spacing=8,
                ),
                button,
            ],
            spacing=6,
        )

    def _preset_button(self, label: str, units: UnitSettings) -> ft.TextButton:
        async def on_click(e: object) -> None:
            await self._on_preset(units)

        return ft.TextButton(label, on_click=on_click, tooltip=preset_summary(units))

    def update(self, units: UnitSettings) -> None:
        """Show the current settings (also after a preset or the quick toggle)."""
        for measurement, button in self.buttons.items():
            button.selected = [getattr(units, measurement).value]
