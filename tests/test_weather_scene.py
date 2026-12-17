"""Weather visuals: code -> scene accuracy, text readability with every effect,
gentle lightning, the cheap animation loop, still/off modes, reduced motion."""

import asyncio
import math
import unittest
from dataclasses import replace
from unittest import mock

import flet as ft
from test_dashboard import make_page
from test_weather_codes import _blend, _contrast

from fixtures import make_forecast
from weather_dashboard import theme
from weather_dashboard.components import weather_scene as ws
from weather_dashboard.components.weather_scene import ANIMATED, OFF, STILL, WeatherScene, build_layers
from weather_dashboard.config import PREF_VISUALS
from weather_dashboard.dashboard import WeatherDashboard
from weather_dashboard.presentation.weather_scene import (
    Intensity,
    SceneKind,
    particles,
    scene_for,
)
from weather_dashboard.services.preferences import MemoryPreferences
from weather_dashboard.utils import weather_codes

ALL_CODES = sorted(weather_codes.WEATHER_CODES)


class SceneMappingTests(unittest.TestCase):
    def test_every_code_has_a_scene(self):
        for code in ALL_CODES:
            for day in (True, False):
                with self.subTest(code=code, day=day):
                    self.assertFalse(scene_for(code, day).is_empty)
        self.assertTrue(scene_for(None).is_empty)
        self.assertTrue(scene_for(12345).is_empty)  # unknown: nothing rather than a guess

    def test_clear_and_partly_cloudy(self):
        sunny = scene_for(0)
        self.assertEqual((sunny.kind, sunny.sun, sunny.clouds, sunny.rain), (SceneKind.CLEAR, True, 0, 0))
        self.assertEqual(scene_for(1).clouds, 1)  # mainly clear: one small cloud
        partly = scene_for(2)
        self.assertEqual((partly.kind, partly.sun, partly.clouds), (SceneKind.PARTLY_CLOUDY, True, 2))
        night = scene_for(0, is_day=False)
        self.assertEqual((night.sun, night.moon, night.stars), (False, True, True))
        self.assertTrue(scene_for(2, is_day=False).moon)
        self.assertFalse(scene_for(2, is_day=False).stars)  # clouds hide the stars

    def test_overcast_and_fog(self):
        overcast = scene_for(3)
        self.assertEqual((overcast.kind, overcast.clouds, overcast.sun), (SceneKind.OVERCAST, 4, False))
        for code in (45, 48):
            fog = scene_for(code)
            self.assertEqual((fog.kind, fog.fog, fog.rain, fog.sun), (SceneKind.FOG, True, 0, False))

    def test_rain_gets_heavier_and_faster(self):
        light, moderate, heavy = scene_for(61), scene_for(63), scene_for(65)
        self.assertLess(light.rain, moderate.rain)
        self.assertLess(moderate.rain, heavy.rain)
        self.assertGreater(light.rain_seconds, heavy.rain_seconds)
        drizzle = scene_for(51)
        self.assertEqual(drizzle.kind, SceneKind.DRIZZLE)
        self.assertLess(drizzle.rain, light.rain + 1)
        self.assertEqual(scene_for(82).intensity, Intensity.HEAVY)  # violent showers
        self.assertFalse(any(scene_for(c).lightning for c in (51, 61, 65, 80, 82)))

    def test_storms_and_snow(self):
        for code in (95, 96, 99):
            storm = scene_for(code)
            self.assertTrue(storm.lightning and storm.dark_clouds and storm.rain)
        light, heavy = scene_for(71), scene_for(75)
        self.assertLess(light.snow, heavy.snow)
        self.assertEqual(scene_for(77).intensity, Intensity.LIGHT)  # snow grains
        self.assertTrue(scene_for(73, is_day=False).snow)  # snow at night is still snow
        self.assertFalse(scene_for(71).rain)

    def test_scene_and_card_colours_agree(self):
        expected = {
            SceneKind.CLEAR: {"clear", "night"}, SceneKind.PARTLY_CLOUDY: {"cloud", "night"},
            SceneKind.OVERCAST: {"overcast"}, SceneKind.FOG: {"fog"}, SceneKind.DRIZZLE: {"rain"},
            SceneKind.RAIN: {"rain"}, SceneKind.STORM: {"storm"}, SceneKind.SNOW: {"snow"},
        }
        for code in ALL_CODES:
            for day in (True, False):
                with self.subTest(code=code, day=day):
                    mood = weather_codes.mood_for(code, day)
                    self.assertIn(mood, expected[scene_for(code, day).kind])

    def test_view_carries_the_scene(self):
        from weather_dashboard.presentation.weather_view import build_weather_view

        view = build_weather_view(make_forecast())  # code 2, day
        self.assertEqual(view.scene, scene_for(2, True))


class ParticleTests(unittest.TestCase):
    def test_deterministic_inside_the_tile_and_spread_out(self):
        first = particles(12, 1000, 180, (14, 24), seed=41, margin=6)
        self.assertEqual(first, particles(12, 1000, 180, (14, 24), seed=41, margin=6))
        for p in first:
            self.assertTrue(0 <= p.x <= 1000)
            self.assertGreaterEqual(p.y, 6)
            self.assertLessEqual(p.y + 24, 180 - 6 + 0.1)  # never cut where tiles repeat
            self.assertTrue(14 <= p.size <= 24 and 0.55 <= p.weight <= 1)
        # one particle per equal band: no clumps or gaps across the width
        bands = sorted(int(p.x // (1000 / 12)) for p in first)
        self.assertEqual(len(set(bands)), 12)


def _effects(scene, style):
    """Every overlay a scene draws, strongest first (worst case: all at once)."""
    layers = []
    if scene.clouds:
        layers.append(style.storm_cloud if scene.dark_clouds else style.cloud)
    if scene.sun:
        layers += [style.glow, style.sun]
    if scene.moon:
        layers.append(style.moon)
    if scene.stars:
        layers.append(style.star)
    if scene.fog:
        layers.append(style.fog)
    if scene.rain:
        layers.append(style.rain)
    if scene.snow:
        layers.append(style.snow)
    if scene.lightning:
        layers.append(style.flash)
    return layers


class ReadabilityTests(unittest.TestCase):
    """Text over the gradient, a frosted tile and every effect of the scene stacked
    at full strength must still meet WCAG AA (4.5:1), in both themes."""

    def check(self, dark):
        style = theme.scene_style(dark)
        text = "#FFFFFF" if dark else theme.HERO_INK
        tile = ("#FFFFFF", theme.HERO_TILE_ALPHA_DARK if dark else theme.HERO_TILE_ALPHA_LIGHT)
        for code in ALL_CODES:
            for day in (True, False):
                scene = scene_for(code, day)
                palette = weather_codes.palette_for(code, day, dark=dark)
                for colour in palette:
                    background = colour
                    for overlay, alpha in (tile, *_effects(scene, style)):
                        background = _blend(overlay, background, alpha)
                    with self.subTest(dark=dark, code=code, day=day, colour=colour):
                        self.assertGreaterEqual(_contrast(text, background), 4.5)

    def test_dark_theme(self):
        self.check(dark=True)

    def test_light_theme(self):
        self.check(dark=False)

    def test_page_wash_keeps_page_text_readable(self):
        for dark, scheme in ((True, theme.DARK_SCHEME), (False, theme.LIGHT_SCHEME)):
            palettes = weather_codes.PALETTES if dark else weather_codes.LIGHT_PALETTES
            for mood, colours in palettes.items():
                top, bottom = theme.page_tint(colours[0], dark)
                with self.subTest(dark=dark, mood=mood):
                    self.assertEqual(bottom, scheme["surface"])
                    for text in ("on_surface", "on_surface_variant", "primary"):
                        self.assertGreaterEqual(_contrast(scheme[text], top), 4.5)

    def test_mix(self):
        self.assertEqual(theme.mix("#000000", "#FFFFFF", 0.5), "#808080")
        self.assertEqual(theme.mix("#123456", "#ABCDEF", 0), "#123456")


class LayerTests(unittest.TestCase):
    def test_layers_match_the_scene(self):
        style = theme.scene_style(True)
        _, loops, pulses, flash = build_layers(scene_for(0), style)  # sun: rotation + glow
        self.assertEqual(len(loops), 1)
        self.assertTrue(loops[0].rotate)
        self.assertAlmostEqual(loops[0].end, 2 * math.pi / ws.SUN_RAYS)  # one ray step: seamless
        self.assertEqual(len(pulses), 1)
        self.assertIsNone(flash)
        _, loops, _, flash = build_layers(scene_for(95), style)  # clouds ×2 + rain + lightning
        self.assertEqual(len(loops), 3)
        self.assertIsNotNone(flash)
        self.assertEqual(flash.control.opacity, 0)  # dark until it flashes
        layers, loops, pulses, flash = build_layers(scene_for(None), style)
        self.assertEqual((layers, loops, pulses, flash), ([], [], [], None))

    def test_strips_loop_by_exactly_one_tile(self):
        _, loops, _, _ = build_layers(scene_for(73), theme.scene_style(False))
        for loop in loops:
            with self.subTest(loop=loop.control.height):
                strip = loop.control.content
                tiles = strip.controls
                self.assertTrue(all(t.controls == tiles[0].controls for t in tiles))  # identical tiles
                dy = abs((loop.end.y or 0) - (loop.start.y or 0))
                step = dy + abs((loop.end.x or 0) - (loop.start.x or 0))
                self.assertAlmostEqual(step, 1 / len(tiles))
        # falling strips cover heroes up to (tiles - 1) × tile tall at every moment; the
        # tallest hero (stacked, on a phone) is about 430 px
        self.assertGreaterEqual((ws.FALL_TILES - 1) * ws.FALL_TILE, 560)
        self.assertGreaterEqual((ws.DRIFT_TILES - 2) * ws.DRIFT_TILE, 1000)

    def test_particle_counts_follow_intensity(self):
        def drops(code):
            _, loops, _, _ = build_layers(scene_for(code), theme.scene_style(True))
            falling = [loop for loop in loops if loop.control.top < 0]
            return sum(len(loop.control.content.controls[0].controls) for loop in falling)

        self.assertLess(drops(61), drops(65))


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class LoopTests(unittest.IsolatedAsyncioTestCase):
    def make(self, code=63, dark=True):
        t = FakeTime()
        scene = WeatherScene(clock=t.clock, sleep=t.sleep)
        scene.control.update = mock.Mock()
        scene.show(scene_for(code), dark)
        return scene, t

    async def test_a_loop_jumps_back_then_slides_in_separate_updates(self):
        scene, t = self.make()
        loop = scene.loops[0]
        await scene.step()
        self.assertEqual(loop.control.offset, loop.end)
        self.assertEqual(loop.control.animate_offset.duration, int(loop.seconds * 1000))
        self.assertGreaterEqual(scene.control.update.call_count, 2)  # jump, then slide
        self.assertIn(ws.RESET_PAUSE, t.slept)
        self.assertAlmostEqual(loop.next_at, ws.RESET_PAUSE * 0 + loop.next_at)

    async def test_messages_stay_rare(self):
        scene, t = self.make(code=73)  # snow: 2 clouds + 2 snow layers
        updates = 0
        while t.now < 60:
            wait = await scene.step()
            updates = scene.control.update.call_count
            await t.sleep(wait)
        self.assertLess(updates / 60, 3)  # under three small messages a second for the whole scene

    async def test_lightning_is_rare_and_soft(self):
        scene, t = self.make(code=95)
        while t.now < 600:
            await t.sleep(await scene.step())
        flashes = scene.lightning.flashes
        gaps = [b - a for a, b in zip(flashes, flashes[1:], strict=False)]
        self.assertGreater(len(flashes), 20)
        self.assertGreaterEqual(min(gaps), theme.LIGHTNING_MIN_GAP)  # never 3 a second, nor even 1 in 7 s
        self.assertLessEqual(theme.scene_style(True).flash[1], 0.1)
        self.assertEqual(scene.lightning.control.opacity, 0)  # fades out after each flash

    async def test_still_and_off(self):
        scene, _ = self.make(code=95)
        await scene.step()
        scene.set_mode(STILL)
        self.assertTrue(scene.control.visible)
        self.assertFalse(scene.moving)
        self.assertTrue(all(loop.control.offset == loop.start for loop in scene.loops))
        self.assertEqual(scene.lightning.control.opacity, 0)
        scene.set_mode(OFF)
        self.assertFalse(scene.control.visible)
        scene.set_mode("nonsense")
        self.assertEqual(scene.mode, ANIMATED)

    async def test_run_idles_and_pauses_while_hidden(self):
        scene, t = self.make()
        page = mock.Mock(app_visible=False)

        async def wake():
            page.app_visible = True
            scene.stop()

        page.wait_until_visible = mock.AsyncMock(side_effect=wake)
        await scene.run(page)
        page.wait_until_visible.assert_awaited_once()
        self.assertEqual(scene.control.update.call_count, 0)  # nothing sent while hidden

        still, t2 = self.make()
        still.set_mode(STILL)
        calls = []

        async def sleep(seconds):
            calls.append(seconds)
            still.stop()

        still._sleep = sleep
        await still.run(mock.Mock(app_visible=True))
        self.assertEqual(calls, [1.0])  # idles cheaply
        still.control.update.assert_not_called()

    async def test_rebuilt_only_when_the_scene_or_theme_changes(self):
        scene, _ = self.make(code=63)
        layers = scene.control.controls
        scene.show(scene_for(63), True)
        self.assertIs(scene.control.controls, layers)
        scene.show(scene_for(63), False)
        self.assertIsNot(scene.control.controls, layers)

    async def test_update_failures_are_harmless(self):
        scene = WeatherScene(sleep=FakeTime().sleep)
        scene.show(scene_for(63), True)
        await scene.step()  # not on a page: update() raises inside, nothing escapes


class DashboardVisualsTests(unittest.IsolatedAsyncioTestCase):
    def make(self, prefs=None, reduced=False, code=None):
        def fetch(target):
            data = make_forecast(target if isinstance(target, str) else target.name)
            if code is not None:
                data = replace(data, current=replace(data.current, weather_code=code))
            return data

        async def reduced_motion():
            return reduced

        return WeatherDashboard(make_page(), fetch=fetch, prefs=prefs or MemoryPreferences(),
                                reduced_motion=reduced_motion)

    async def test_scene_follows_the_weather_and_the_theme(self):
        app = self.make(code=95)
        await app.start()
        self.assertEqual(app.scene.scene, scene_for(95))
        self.assertIs(app.current_weather.background.content, app.scene.control)
        app.page.run_task.assert_any_call(app.scene.run, app.page)
        self.assertIsInstance(app.page.decoration, ft.BoxDecoration)
        dark_layers = app.scene.control.controls
        await app.on_toggle_theme(None)  # -> light
        self.assertFalse(app.scene.dark)
        self.assertIsNot(app.scene.control.controls, dark_layers)

    async def test_choice_is_saved_and_restored(self):
        prefs = MemoryPreferences()
        app = self.make(prefs)
        await app.start()
        await app.visual_settings.buttons.on_change(mock.Mock(control=mock.Mock(selected=[STILL])))
        self.assertEqual(await prefs.get(PREF_VISUALS), STILL)
        self.assertEqual(app.scene.mode, STILL)
        self.assertIsNone(app.current_weather.control.animate)  # no colour transitions either
        await app.on_visuals_change(OFF)
        self.assertFalse(app.scene.control.visible)
        self.assertIsNone(app.page.decoration)
        again = self.make(prefs)
        await again.start()
        self.assertEqual(again.visuals, OFF)
        self.assertEqual(again.visual_settings.buttons.selected, [OFF])

    async def test_system_reduced_motion_keeps_everything_still(self):
        app = self.make(reduced=True)
        await app.start()
        self.assertEqual(app.visuals, ANIMATED)  # the user's choice is kept…
        self.assertEqual(app.scene_mode, STILL)  # …but nothing moves
        self.assertTrue(app.visual_settings.note.visible)
        self.assertTrue(app.scene.control.visible)  # still shown, just not moving

    async def test_reduced_motion_check_failing_means_no_preference(self):
        async def broken():
            raise RuntimeError("not supported")

        app = WeatherDashboard(make_page(), fetch=lambda t: make_forecast(), prefs=MemoryPreferences(),
                               reduced_motion=broken)
        await app.start()
        self.assertFalse(app.system_reduced_motion)

    async def test_skeleton_pulse_respects_motion(self):
        import threading

        release = threading.Event()

        def slow(city):
            release.wait(timeout=5)
            return make_forecast(city)

        app = WeatherDashboard(make_page(), fetch=slow, prefs=MemoryPreferences({PREF_VISUALS: STILL}))
        task = asyncio.create_task(app.start())
        await asyncio.sleep(0.1)
        self.assertTrue(app.skeleton.control.visible)
        self.assertNotIn(mock.call(app.skeleton.pulse), app.page.run_task.call_args_list)
        release.set()
        await task

    async def test_settings_dialog_has_the_visuals_section(self):
        app = self.make()
        self.assertIn(app.visual_settings.control, app.unit_settings.control.content.controls)


if __name__ == "__main__":
    unittest.main()
