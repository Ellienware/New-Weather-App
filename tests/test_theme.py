"""The design system: both colour schemes meet WCAG AA where text sits on cards,
the hero stays readable on its frosted tiles, and no component hard-codes a hex
colour (which would not follow the theme)."""

import re
import unittest

from test_weather_codes import _blend, _contrast

from fixtures import PROJECT_DIR
from weather_dashboard import theme
from weather_dashboard.components.daily_forecast import BAR_MIN, CHEVRON_W, GAP, RAIN_W, ROW_FIXED, row_plan
from weather_dashboard.utils import weather_codes

CARDS = ("surface", "surface_container", "surface_container_high")
SCHEMES = {"light": theme.LIGHT_SCHEME, "dark": theme.DARK_SCHEME}


class SchemeContrastTests(unittest.TestCase):
    def check(self, fg_key, bg_keys, minimum=4.5):
        for name, scheme in SCHEMES.items():
            for bg in bg_keys:
                with self.subTest(theme=name, text=fg_key, on=bg):
                    self.assertGreaterEqual(_contrast(scheme[fg_key], scheme[bg]), minimum)

    def test_body_and_secondary_text(self):
        self.check("on_surface", (*CARDS, "surface_container_highest"))
        self.check("on_surface_variant", CARDS)

    def test_rain_figures(self):  # tertiary = rain, written as small text on cards
        self.check("tertiary", CARDS)

    def test_accent_text_and_buttons(self):
        self.check("primary", ("surface_container", "surface"))  # text buttons, links
        self.check("primary", ("surface_container_high",), minimum=3)  # icons (non-text)
        self.check("on_primary", ("primary",))  # filled buttons
        self.check("on_primary_container", ("primary_container",))  # "Now" tile, icon badges
        self.check("on_error_container", ("error_container",))  # the error banner
        self.check("on_inverse_surface", ("inverse_surface",))  # confirmations (snackbars)

    def test_both_schemes_define_the_same_tokens(self):
        self.assertEqual(set(theme.LIGHT_SCHEME), set(theme.DARK_SCHEME))
        self.assertEqual(theme.color_scheme(dark=False).tertiary, theme.LIGHT_SCHEME["tertiary"])
        self.assertEqual(theme.app_theme(dark=True).color_scheme.surface, theme.DARK_BG)


class HeroContrastTests(unittest.TestCase):
    def test_text_on_frosted_tiles(self):
        # Dark theme: white text on the gradient lightened by the frosted tiles.
        for name, colours in weather_codes.PALETTES.items():
            for colour in colours:
                with self.subTest(theme="dark", palette=name, colour=colour):
                    tile = _blend("#FFFFFF", colour, theme.HERO_TILE_ALPHA_DARK)
                    self.assertGreaterEqual(_contrast("#FFFFFF", tile), 4.5)
        # Light theme: dark ink on pastels lightened by the frosted tiles.
        for name, colours in weather_codes.LIGHT_PALETTES.items():
            for colour in colours:
                with self.subTest(theme="light", palette=name, colour=colour):
                    tile = _blend("#FFFFFF", colour, theme.HERO_TILE_ALPHA_LIGHT)
                    self.assertGreaterEqual(_contrast(theme.HERO_INK, tile), 4.5)


class NoHardCodedColourTests(unittest.TestCase):
    """Colours belong in theme.py (tested above); components use theme tokens."""

    HEX = re.compile(r"[\"']#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?[\"']")

    def test_components_and_dashboard_use_tokens(self):
        package = PROJECT_DIR / "weather_dashboard"
        files = [*(package / "components").glob("*.py"), package / "dashboard.py"]
        for path in files:
            with self.subTest(file=path.name):
                self.assertEqual(self.HEX.findall(path.read_text(encoding="utf-8")), [])


class MobileFitTests(unittest.TestCase):
    def test_day_rows_never_overflow_their_card(self):
        for page_width in range(320, 1500, 10):
            layout = theme.compute_layout(page_width)
            card = layout.side_width or layout.content_width
            bar, show_rain = row_plan(card)
            used = ROW_FIXED - (0 if show_rain else RAIN_W + GAP) + bar
            with self.subTest(page_width=page_width):
                self.assertLessEqual(used, card - 2 * theme.CARD_PADDING)
                self.assertGreaterEqual(bar, BAR_MIN)
        self.assertGreater(CHEVRON_W, 0)

    def test_touch_targets(self):
        self.assertGreaterEqual(theme.TOUCH_TARGET, 48)


if __name__ == "__main__":
    unittest.main()
