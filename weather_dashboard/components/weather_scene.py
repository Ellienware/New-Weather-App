"""Animated weather behind the hero's text: sun, moon and stars, drifting clouds,
rain, snow, mist and gentle lightning, built from plain Flet controls (no assets,
no animation library).

How it stays light:

* Each moving layer is one *strip* of identical tiles (a row of clouds, a column
  of rain). Flutter's implicit animation slides the whole strip by exactly one
  tile; then it jumps back without animation, which looks identical because the
  tiles repeat. That is two tiny messages per loop for the whole layer, never a
  message per particle or per frame, and Flutter does all the drawing.
* Glows and twinkling stars fade between two values (one message per fade).
* Nothing runs while the window or tab is hidden, while there is no forecast, in
  "Still" mode, or when the system asks for reduced motion. Then the same scene
  is drawn without movement, so the visuals never depend on animation working.

Readability: every effect is drawn behind the text at an opacity checked against
WCAG AA for every weather gradient (tests/test_weather_scene.py), and lightning is
a soft, brief brightening at most once every seven seconds.
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import flet as ft

from ..presentation.weather_scene import Particle, Scene, particles
from ..theme import (
    LIGHTNING_FADE_MS,
    LIGHTNING_MAX_GAP,
    LIGHTNING_MIN_GAP,
    LIGHTNING_RISE_MS,
    SceneStyle,
    Tint,
    scene_style,
)

ANIMATED, STILL, OFF = "animated", "still", "off"
MODES = (ANIMATED, STILL, OFF)
SCENE_WIDTH = 1100  # px covered horizontally by falling layers (wider than any hero)
SCENE_MARGIN = 50  # px a slanted strip reaches past the left edge
FALL_TILE = 200  # px: one repeat of rain/snow
FALL_TILES = 4  # tiles per falling strip: covers heroes up to (4 - 1) × 200 px tall
RAIN_SLANT = 0.16  # radians: the whole rain strip leans (one transform, not one per drop)
DRIFT_TILE = 500  # px: one repeat of clouds/mist
DRIFT_TILES = 5
RESET_PAUSE = 0.05  # s between "jump back" and "slide" so they are separate frames
FOG_BAND = 360  # px: one mist band (fits inside a drift tile, so no seams)
SUN_RAYS = 8  # WB_SUNNY has 8 rays: turning by 1/8 of a circle loops seamlessly


def _colour(value: Tint, weight: float = 1.0) -> str:
    colour, alpha = value
    return ft.Colors.with_opacity(round(alpha * weight, 3), colour)


# ---- Moving parts -----------------------------------------------------------------------------
@dataclass
class Loop:
    """A strip that slides one tile per `seconds` forever (seamlessly)."""

    control: ft.Container
    seconds: float
    start: Any  # ft.Offset for strips, an angle (radians) for rotation
    end: Any
    rotate: bool = False  # rotation (sun rays) instead of sliding
    next_at: float = 0.0

    def _set(self, value: Any, animation: ft.Animation) -> None:
        if self.rotate:
            self.control.animate_rotation = animation
            self.control.rotate = ft.Rotate(value, alignment=ft.Alignment.CENTER)
        else:
            self.control.animate_offset = animation
            self.control.offset = value

    def jump_back(self) -> None:
        self._set(self.start, ft.Animation(0))

    def slide(self) -> None:
        self._set(self.end, ft.Animation(int(self.seconds * 1000), ft.AnimationCurve.LINEAR))


@dataclass
class Pulse:
    """Fades opacity between two values (glows, twinkling stars)."""

    control: ft.Control
    seconds: float
    low: float
    high: float
    next_at: float = 0.0
    up: bool = True

    def step(self) -> None:
        self.control.animate_opacity = ft.Animation(int(self.seconds * 1000), ft.AnimationCurve.EASE_IN_OUT)
        self.control.opacity = self.high if self.up else self.low
        self.up = not self.up


@dataclass
class Lightning:
    control: ft.Container
    rng: random.Random = field(default_factory=lambda: random.Random(7))
    next_at: float = 0.0
    flashes: list[float] = field(default_factory=list)  # times of past flashes (tests read them)

    def schedule(self, now: float) -> None:
        self.next_at = now + self.rng.uniform(LIGHTNING_MIN_GAP, LIGHTNING_MAX_GAP)


# ---- Building the layers -------------------------------------------------------------------------------
def _tile(width: float, height: float, children: list[ft.Control]) -> ft.Stack:
    return ft.Stack(children, width=width, height=height, clip_behavior=ft.ClipBehavior.HARD_EDGE)


def _falling_strip(children: list[ft.Control], seconds: float,
                   slant: float = 0.0) -> tuple[ft.Container, Loop]:
    """A column of identical tiles sliding down one tile per loop."""
    strip = ft.Column([_tile(SCENE_WIDTH, FALL_TILE, children) for _ in range(FALL_TILES)], spacing=0)
    holder = ft.Container(strip, left=-SCENE_MARGIN if slant else 0, top=-FALL_TILE, width=SCENE_WIDTH,
                          height=FALL_TILE * FALL_TILES, offset=ft.Offset(0, 0),
                          rotate=ft.Rotate(slant) if slant else None)
    return holder, Loop(holder, seconds, ft.Offset(0, 0), ft.Offset(0, 1 / FALL_TILES))


def _drifting_strip(make_tile: Callable[[], list[ft.Control]], height: float, top: float, seconds: float,
                    direction: int = 1) -> tuple[ft.Container, Loop]:
    """A row of identical tiles drifting sideways one tile per loop."""
    strip = ft.Row([_tile(DRIFT_TILE, height, make_tile()) for _ in range(DRIFT_TILES)], spacing=0)
    step = 1 / DRIFT_TILES
    start, end = ft.Offset(0, 0), ft.Offset(step if direction > 0 else -step, 0)
    holder = ft.Container(strip, left=-DRIFT_TILE * (2 if direction < 0 else 1), top=top,
                          width=DRIFT_TILE * DRIFT_TILES, height=height, offset=ft.Offset(0, 0))
    return holder, Loop(holder, seconds, start, end)


def _cloud(p: Particle, colour: Tint) -> ft.Control:
    """A soft cloud: three overlapping puffs on a rounded base, in solid colour.
    The whole strip of clouds is faded once (see build_layers), so overlaps don't
    show as rings and only one translucent layer is drawn per strip."""
    w = p.size
    fill = colour[0]

    def puff(left: float, top: float, d: float) -> ft.Container:
        return ft.Container(left=left, top=top, width=d, height=d, border_radius=d / 2, bgcolor=fill)

    return ft.Stack(
        [
            puff(w * 0.10, w * 0.22, w * 0.38),
            puff(w * 0.30, w * 0.02, w * 0.50),
            puff(w * 0.56, w * 0.18, w * 0.36),
            ft.Container(left=0, top=w * 0.36, width=w, height=w * 0.24, border_radius=w * 0.12,
                         bgcolor=fill),
        ],
        left=p.x, top=p.y, width=w, height=w * 0.62,
    )


def build_layers(scene: Scene, style: SceneStyle) -> tuple[list[ft.Control], list[Loop], list[Pulse],
                                                           Lightning | None]:
    """All controls for a scene, back to front, plus what moves."""
    layers: list[ft.Control] = []
    loops: list[Loop] = []
    pulses: list[Pulse] = []
    lightning: Lightning | None = None

    if scene.stars:
        for group, seed in ((0, 11), (1, 12)):
            dots = [ft.Container(left=p.x, top=p.y, width=p.size, height=p.size, border_radius=p.size / 2,
                                 bgcolor=_colour(style.star, p.weight))
                    for p in particles(14, SCENE_WIDTH, 260, (1.5, 3.0), seed=seed, margin=4)]
            stars = ft.Stack(dots, left=0, top=0, width=SCENE_WIDTH, height=260,
                             opacity=1.0 if group else 0.5)
            layers.append(stars)
            pulses.append(Pulse(stars, 3.5 + group, 0.35, 1.0, up=bool(group)))
    if scene.sun:
        glow = ft.Container(
            right=-70, top=-70, width=300, height=300, border_radius=150,
            gradient=ft.RadialGradient(
                colors=[_colour(style.glow), ft.Colors.with_opacity(0, style.glow[0])]
            ),
            opacity=1.0,
        )
        sun = ft.Container(
            ft.Icon(ft.Icons.WB_SUNNY_ROUNDED, size=170, color=_colour(style.sun)),
            right=-20, top=-24, width=170, height=170, rotate=ft.Rotate(0, alignment=ft.Alignment.CENTER),
        )
        layers += [glow, sun]
        pulses.append(Pulse(glow, 5.0, 0.6, 1.0))
        loops.append(Loop(sun, 40.0, 0.0, 2 * math.pi / SUN_RAYS, rotate=True))
    if scene.moon:
        layers.append(ft.Container(
            ft.Icon(ft.Icons.NIGHTLIGHT_ROUND_ROUNDED, size=120, color=_colour(style.moon)),
            right=24, top=8, rotate=ft.Rotate(-0.4),
        ))
    if scene.clouds:
        colour = style.storm_cloud if scene.dark_clouds else style.cloud
        for depth, (seed, size, top, seconds, direction) in enumerate(
            ((21, (150, 230), -30, 95.0, 1), (22, (110, 170), 10, 70.0, -1))
        ):
            count = max(1, scene.clouds - depth)

            def make(seed=seed, size=size, count=count) -> list[ft.Control]:
                # x stays within the tile minus the widest cloud: no cloud is cut
                # where the tiles repeat.
                return [_cloud(p, colour) for p in particles(count, DRIFT_TILE - size[1], 40, size,
                                                             seed=seed, margin=0)]

            holder, loop = _drifting_strip(make, 200, top, seconds, direction)
            holder.opacity = round(colour[1] * (1.0 if depth == 0 else 0.8), 3)  # faded as a whole
            layers.append(holder)
            loops.append(loop)
    if scene.fog:
        for seed, top, seconds, direction in ((31, 40, 60.0, 1), (32, 140, 85.0, -1)):
            def bands(seed=seed) -> list[ft.Control]:
                return [
                    ft.Container(
                        left=p.x, top=p.y, width=FOG_BAND, height=p.size, border_radius=p.size / 2,
                        gradient=ft.LinearGradient(colors=[ft.Colors.with_opacity(0, style.fog[0]),
                                                           _colour(style.fog, p.weight),
                                                           ft.Colors.with_opacity(0, style.fog[0])]),
                    )
                    for p in particles(3, DRIFT_TILE - FOG_BAND, 260, (36, 64), seed=seed, margin=4)
                ]

            holder, loop = _drifting_strip(bands, 340, top, seconds, direction)
            layers.append(holder)
            loops.append(loop)
    if scene.rain:
        drizzle = scene.kind.value == "drizzle"
        length = (8, 12) if drizzle else (14, 24)
        drops = [
            ft.Container(left=p.x, top=p.y, width=1.5 if drizzle else 2, height=p.size, border_radius=1,
                         bgcolor=_colour(style.rain, p.weight))
            for p in particles(scene.rain, SCENE_WIDTH, FALL_TILE, length, seed=41, margin=6)
        ]
        holder, loop = _falling_strip(drops, scene.rain_seconds, slant=RAIN_SLANT)
        layers.append(holder)
        loops.append(loop)
    if scene.snow:
        for seed, seconds, size in ((51, 9.0, (4, 7)), (52, 13.0, (2.5, 4.5))):
            flakes = [
                ft.Container(left=p.x, top=p.y, width=p.size, height=p.size, border_radius=p.size / 2,
                             bgcolor=_colour(style.snow, p.weight))
                for p in particles(scene.snow, SCENE_WIDTH, FALL_TILE, size, seed=seed, margin=6)
            ]
            holder, loop = _falling_strip(flakes, seconds)
            layers.append(holder)
            loops.append(loop)
    if scene.lightning:
        flash = ft.Container(left=0, top=0, right=0, bottom=0, bgcolor=_colour(style.flash), opacity=0)
        layers.append(flash)
        lightning = Lightning(flash)
    return layers, loops, pulses, lightning


# ---- The scene -------------------------------------------------------------------------------------------
class WeatherScene:
    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep):
        self._clock = clock
        self._sleep = sleep
        self.scene: Scene | None = None
        self.dark = True
        self.mode = ANIMATED
        self.loops: list[Loop] = []
        self.pulses: list[Pulse] = []
        self.lightning: Lightning | None = None
        self.control = ft.Stack([], clip_behavior=ft.ClipBehavior.HARD_EDGE, expand=True)
        self._built: tuple[Scene, bool] | None = None
        self.running = False

    @property
    def moving(self) -> bool:
        return self.mode == ANIMATED and bool(self.loops or self.pulses or self.lightning)

    def show(self, scene: Scene, dark: bool) -> None:
        """Draw a scene (rebuilt only when the scene or the theme changes)."""
        self.scene, self.dark = scene, dark
        if self._built == (scene, dark):
            return
        self._built = (scene, dark)
        layers, self.loops, self.pulses, self.lightning = build_layers(scene, scene_style(dark))
        self.control.controls = layers
        now = self._clock()
        for item in (*self.loops, *self.pulses):
            item.next_at = now
        if self.lightning:
            self.lightning.schedule(now)
        self.control.visible = self.mode != OFF

    def set_mode(self, mode: str) -> None:
        """ANIMATED, STILL (drawn, not moving) or OFF (not drawn)."""
        self.mode = mode if mode in MODES else ANIMATED
        self.control.visible = self.mode != OFF
        if self.mode != ANIMATED:
            self._rest()

    def _rest(self) -> None:
        """Put everything at its starting point, still and readable."""
        for loop in self.loops:
            loop.jump_back()
        for pulse in self.pulses:
            pulse.control.animate_opacity = None
            pulse.control.opacity = pulse.high
        if self.lightning:
            self.lightning.control.opacity = 0

    def _push(self) -> bool:
        try:
            self.control.update()
            return True
        except Exception:  # not on a page (yet), or the page is gone
            return False

    async def step(self) -> float:
        """Advance whatever is due; returns seconds until the next thing is due."""
        now = self._clock()
        due = [loop for loop in self.loops if loop.next_at <= now]
        if due:
            for loop in due:
                loop.jump_back()
            self._push()
            await self._sleep(RESET_PAUSE)
            for loop in due:
                loop.slide()
                loop.next_at = now + loop.seconds
        for pulse in self.pulses:
            if pulse.next_at <= now:
                pulse.step()
                pulse.next_at = now + pulse.seconds
        flash = self.lightning
        if flash is not None and flash.next_at <= now:
            flash.flashes.append(now)
            flash.control.animate_opacity = ft.Animation(LIGHTNING_RISE_MS, ft.AnimationCurve.EASE_OUT)
            flash.control.opacity = 1
            self._push()
            await self._sleep(LIGHTNING_RISE_MS / 1000)
            flash.control.animate_opacity = ft.Animation(LIGHTNING_FADE_MS, ft.AnimationCurve.EASE_IN)
            flash.control.opacity = 0
            flash.schedule(now)
        self._push()
        upcoming = [item.next_at for item in (*self.loops, *self.pulses)]
        if flash is not None:
            upcoming.append(flash.next_at)
        return max(0.05, min(upcoming, default=now + 1) - self._clock())

    async def run(self, page: Any) -> None:
        """The animation loop (a page task). Idles cheaply when nothing should move
        and waits while the window or tab is hidden."""
        self.running = True
        while self.running:
            if not self.moving or not self.control.visible:
                await self._sleep(1.0)
                continue
            if getattr(page, "app_visible", True) is False:
                await page.wait_until_visible()
                now = self._clock()
                for item in (*self.loops, *self.pulses):
                    item.next_at = now  # restart cleanly instead of catching up
                continue
            wait = await self.step()
            await self._sleep(min(wait, 1.0))

    def stop(self) -> None:
        self.running = False
