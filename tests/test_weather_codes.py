import unittest

import fixtures  # noqa: F401  (puts the project on sys.path)
from weather_dashboard.theme import SOFT_WHITE_ALPHA
from weather_dashboard.utils import weather_codes

ALL_WMO_CODES = {0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67,
                 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99}


def _luminance(hex_color):
    channels = [int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _blend_white(bg_hex, alpha):
    rgb = [int(bg_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(c + alpha * (255 - c)):02x}" for c in rgb)


class CodeTests(unittest.TestCase):
    def test_every_wmo_code_is_mapped(self):
        self.assertEqual(ALL_WMO_CODES - set(weather_codes.WEATHER_CODES), set())

    def test_known_and_unknown(self):
        self.assertEqual(weather_codes.describe(63), ("Rain", "UMBRELLA"))
        self.assertEqual(weather_codes.describe(66)[0], "Freezing rain")
        self.assertEqual(weather_codes.describe(12345), ("Unknown conditions", "CLOUD"))
        self.assertEqual(weather_codes.describe(None), ("Unknown conditions", "CLOUD"))

    def test_night_swaps_the_sun_for_a_moon(self):
        self.assertEqual(weather_codes.describe(0, is_day=True)[1], "WB_SUNNY")
        self.assertEqual(weather_codes.describe(0, is_day=False)[1], "NIGHTLIGHT_ROUND")
        self.assertEqual(weather_codes.describe(63, is_day=False)[1], "UMBRELLA")

    def test_palettes(self):
        self.assertEqual(weather_codes.palette_for(0), weather_codes.PALETTES["clear"])
        self.assertEqual(weather_codes.palette_for(2), weather_codes.PALETTES["cloud"])
        self.assertEqual(weather_codes.palette_for(3), weather_codes.PALETTES["overcast"])
        self.assertEqual(weather_codes.palette_for(45), weather_codes.PALETTES["fog"])
        self.assertEqual(weather_codes.palette_for(3, is_day=False), weather_codes.PALETTES["overcast"])
        self.assertEqual(weather_codes.palette_for(73, is_day=False), weather_codes.PALETTES["snow"])
        self.assertEqual(weather_codes.palette_for(65), weather_codes.PALETTES["rain"])
        self.assertEqual(weather_codes.palette_for(85), weather_codes.PALETTES["snow"])
        self.assertEqual(weather_codes.palette_for(95), weather_codes.PALETTES["storm"])
        self.assertEqual(weather_codes.palette_for(0, is_day=False), weather_codes.PALETTES["night"])
        self.assertEqual(weather_codes.palette_for(95, is_day=False), weather_codes.PALETTES["storm"])
        self.assertEqual(weather_codes.palette_for(999), weather_codes.PALETTES["cloud"])

    def test_text_contrast_meets_wcag_aa_on_every_gradient_colour(self):
        for name, colours in weather_codes.PALETTES.items():
            for colour in colours:
                with self.subTest(palette=name, colour=colour):
                    self.assertGreaterEqual(_contrast("#FFFFFF", colour), 4.5)
                    soft = _blend_white(colour, SOFT_WHITE_ALPHA)
                    self.assertGreaterEqual(_contrast(soft, colour), 4.5)


class LevelColourTests(unittest.TestCase):
    def test_every_uv_and_aqi_label_has_a_colour(self):
        from weather_dashboard.theme import LEVEL_COLORS
        from weather_dashboard.utils import formatter as f

        labels = {label for _, label in f.UV_BANDS + f.AQI_BANDS} | {"Extreme", "Hazardous"}
        self.assertEqual(labels - set(LEVEL_COLORS), set())

    def test_level_chip_text_meets_wcag_aa(self):
        from weather_dashboard.theme import LEVEL_COLORS

        for label, (bg, fg) in LEVEL_COLORS.items():
            with self.subTest(level=label):
                self.assertGreaterEqual(_contrast(fg, bg), 4.5)


class LightPaletteTests(unittest.TestCase):
    def test_every_mood_has_both_palettes(self):
        self.assertEqual(set(weather_codes.PALETTES), set(weather_codes.LIGHT_PALETTES))
        self.assertEqual(weather_codes.mood_for(95), "storm")
        self.assertEqual(weather_codes.mood_for(0, is_day=False), "night")
        self.assertEqual(weather_codes.palette_for(0, dark=False), weather_codes.LIGHT_PALETTES["clear"])
        self.assertEqual(weather_codes.palette_for_mood("nonsense", dark=False),
                         weather_codes.LIGHT_PALETTES["cloud"])

    def test_dark_ink_meets_wcag_aa_on_every_light_gradient_colour(self):
        from weather_dashboard.theme import HERO_INK, HERO_INK_SOFT_ALPHA

        for name, colours in weather_codes.LIGHT_PALETTES.items():
            for colour in colours:
                with self.subTest(palette=name, colour=colour):
                    self.assertGreaterEqual(_contrast(HERO_INK, colour), 4.5)
                    soft = _blend(HERO_INK, colour, HERO_INK_SOFT_ALPHA)
                    self.assertGreaterEqual(_contrast(soft, colour), 4.5)


def _blend(fg_hex, bg_hex, alpha):
    """fg drawn at `alpha` opacity over bg."""
    fg = [int(fg_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    bg = [int(bg_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(b + alpha * (f - b)):02x}" for f, b in zip(fg, bg, strict=True))


if __name__ == "__main__":
    unittest.main()
