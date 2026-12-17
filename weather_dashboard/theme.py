from __future__ import annotations

from dataclasses import dataclass

import flet as ft

# ---- Spacing, radii, type --------------------------------------------------------------
SPACE_XS, SPACE_S, SPACE_M, SPACE_L, SPACE_XL, SPACE_XXL = 4, 8, 12, 16, 24, 32
RADIUS_CARD = 24
RADIUS_HERO = 30
RADIUS_TILE = 18
RADIUS_PILL = 999
CARD_PADDING = 20
SECTION_GAP = 20  # between cards
TOUCH_TARGET = 48  # minimum size of anything tappable (Material / WCAG 2.5.5)
ANIMATION_MS = 220
HERO_ANIMATION_MS = 450

# Font sizes (Roboto, Flet's default, so nothing is downloaded at start-up).
TYPE_DISPLAY = 96  # the hero temperature
TYPE_DISPLAY_COMPACT = 72
TYPE_TITLE = 22  # place name
TYPE_SECTION = 16  # card headings
TYPE_BODY = 14
TYPE_LABEL = 13
TYPE_CAPTION = 12
TYPE_VALUE = 20  # statistic values

# ---- Colour schemes ----------------------------------------------------------------------
# Hand-picked rather than seed-generated so contrast is known (and tested). Rain uses
# the scheme's *tertiary* colour, so it re-colours with the theme like everything else.
DARK_SCHEME: dict[str, str] = {
    "primary": "#8AB4FF", "on_primary": "#0A1A3A",
    "primary_container": "#1E3A8A", "on_primary_container": "#DCE7FF",
    "secondary": "#A9B8D6", "on_secondary": "#111A2E",
    "secondary_container": "#26344F", "on_secondary_container": "#E1E9F7",
    "tertiary": "#6CB8FF", "on_tertiary": "#00213D",
    "tertiary_container": "#0F3A66", "on_tertiary_container": "#D6EBFF",
    "error": "#FF8A80", "on_error": "#3B0A0A",
    "error_container": "#5C1A1A", "on_error_container": "#FFDAD6",
    "surface": "#0A0F1C", "on_surface": "#E8EEF8", "on_surface_variant": "#A3B1C9",
    "surface_container_lowest": "#080C17", "surface_container_low": "#0F1626",
    "surface_container": "#131C30", "surface_container_high": "#1A2540",
    "surface_container_highest": "#24314F",
    "outline": "#5B6B8C", "outline_variant": "#26344F",
    "shadow": "#000000", "scrim": "#000000",
    "inverse_surface": "#E8EEF8", "on_inverse_surface": "#131C30", "inverse_primary": "#2563EB",
    "surface_tint": "#131C30",
}
LIGHT_SCHEME: dict[str, str] = {
    "primary": "#1D4ED8", "on_primary": "#FFFFFF",
    "primary_container": "#DBE7FF", "on_primary_container": "#0B2A6B",
    "secondary": "#475569", "on_secondary": "#FFFFFF",
    "secondary_container": "#E2E8F4", "on_secondary_container": "#0F172A",
    "tertiary": "#1D4ED8", "on_tertiary": "#FFFFFF",
    "tertiary_container": "#DCEBFF", "on_tertiary_container": "#0B2A6B",
    "error": "#B3261E", "on_error": "#FFFFFF",
    "error_container": "#FDE2E0", "on_error_container": "#5F1410",
    "surface": "#EEF2F8", "on_surface": "#0F172A", "on_surface_variant": "#475569",
    "surface_container_lowest": "#FFFFFF", "surface_container_low": "#F7F9FC",
    "surface_container": "#FFFFFF", "surface_container_high": "#F1F4FA",
    "surface_container_highest": "#E5EAF3",
    "outline": "#8A97AB", "outline_variant": "#E2E8F0",
    "shadow": "#0F172A", "scrim": "#000000",
    "inverse_surface": "#1E293B", "on_inverse_surface": "#F1F5F9", "inverse_primary": "#8AB4FF",
    "surface_tint": "#FFFFFF",
}
# Page background behind the cards (the scheme's surface; also used for page.bgcolor).
DARK_BG = DARK_SCHEME["surface"]
LIGHT_BG = LIGHT_SCHEME["surface"]
SEED_COLOR = ft.Colors.BLUE  # only for anything Flet derives that the scheme leaves unset


def color_scheme(dark: bool) -> ft.ColorScheme:
    return ft.ColorScheme(**(DARK_SCHEME if dark else LIGHT_SCHEME))


def app_theme(dark: bool) -> ft.Theme:
    scheme = DARK_SCHEME if dark else LIGHT_SCHEME
    return ft.Theme(
        color_scheme_seed=SEED_COLOR,
        color_scheme=color_scheme(dark),
        use_material3=True,
        # A visible focus ring for keyboard users, a soft tint on hover.
        focus_color=ft.Colors.with_opacity(0.24, scheme["primary"]),
        hover_color=ft.Colors.with_opacity(0.06, scheme["on_surface"]),
        tooltip_theme=ft.TooltipTheme(wait_duration=400),
    )


# ---- Cards -------------------------------------------------------------------------------
CARD_BORDER = ft.Colors.OUTLINE_VARIANT
CARD_SHADOW_ALPHA = 0.06  # light theme only: a whisper of depth
HOVER_TINT = ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE)


def card_shadow(dark: bool) -> ft.BoxShadow | None:
    """Cards float on a soft shadow in the light theme; in the dark theme a border
    separates them instead (shadows don't read on dark backgrounds)."""
    if dark:
        return None
    return ft.BoxShadow(blur_radius=24, offset=ft.Offset(0, 8),
                        color=ft.Colors.with_opacity(CARD_SHADOW_ALPHA, LIGHT_SCHEME["shadow"]))


# ---- The hero (current weather) card -------------------------------------------------------
# Its gradient follows the weather (utils/weather_codes: PALETTES for the dark theme,
# LIGHT_PALETTES for the light one); text and frosted tiles follow the theme.
WHITE = ft.Colors.WHITE
SOFT_WHITE_ALPHA = 0.88
SOFT_WHITE = ft.Colors.with_opacity(SOFT_WHITE_ALPHA, ft.Colors.WHITE)
HERO_INK = "#0F172A"  # light theme: dark text on pastel gradients
HERO_INK_SOFT_ALPHA = 0.78
# White frosting of the hero's tiles. Kept light enough that the tile text stays
# above 4.5:1 on every gradient (tests/test_theme.py).
HERO_TILE_ALPHA_DARK = 0.12
HERO_TILE_ALPHA_LIGHT = 0.55


@dataclass(frozen=True)
class HeroStyle:
    text: str
    muted: str
    tile: str  # frosted tiles and pills on the gradient
    shadow: ft.BoxShadow


def hero_style(dark: bool) -> HeroStyle:
    if dark:
        return HeroStyle(
            text=WHITE, muted=SOFT_WHITE, tile=ft.Colors.with_opacity(HERO_TILE_ALPHA_DARK, ft.Colors.WHITE),
            shadow=ft.BoxShadow(blur_radius=40, offset=ft.Offset(0, 18),
                                color=ft.Colors.with_opacity(0.45, "#000000")),
        )
    return HeroStyle(
        text=HERO_INK, muted=ft.Colors.with_opacity(HERO_INK_SOFT_ALPHA, HERO_INK),
        tile=ft.Colors.with_opacity(HERO_TILE_ALPHA_LIGHT, ft.Colors.WHITE),
        shadow=ft.BoxShadow(blur_radius=36, offset=ft.Offset(0, 16),
                            color=ft.Colors.with_opacity(0.12, HERO_INK)),
    )


def make_gradient(colors) -> ft.LinearGradient:
    return ft.LinearGradient(
        begin=ft.Alignment.TOP_LEFT,
        end=ft.Alignment.BOTTOM_RIGHT,
        colors=list(colors),
    )


# ---- Weather effects (the animated scene behind the hero's text) --------------------------
# (colour, opacity) per effect and theme. The opacities are what keeps text
# readable: tests/test_weather_scene.py stacks every effect a scene uses (plus the
# frosted tiles) on each gradient and checks the text still meets WCAG AA.
Tint = tuple[str, float]


@dataclass(frozen=True)
class SceneStyle:
    rain: Tint
    snow: Tint
    cloud: Tint
    storm_cloud: Tint
    fog: Tint
    sun: Tint
    glow: Tint
    moon: Tint
    star: Tint
    flash: Tint  # the lightning flash at its peak (momentary)
    page_tint: float  # how much of the weather colour washes the top of the page


SCENE_DARK = SceneStyle(
    rain=("#DBEAFE", 0.09),
    snow=("#FFFFFF", 0.10),
    cloud=("#FFFFFF", 0.06),
    storm_cloud=("#E2E8F0", 0.06),
    fog=("#E5E7EB", 0.07),
    sun=("#FDBA74", 0.07),
    glow=("#FCD34D", 0.05),
    moon=("#F8FAFC", 0.08),
    star=("#FFFFFF", 0.12),
    flash=("#E0E7FF", 0.08),
    page_tint=0.16,
)
SCENE_LIGHT = SceneStyle(
    rain=("#1E40AF", 0.22),
    snow=("#60A5FA", 0.35),
    cloud=("#FFFFFF", 0.55),
    storm_cloud=("#475569", 0.14),
    fog=("#FFFFFF", 0.45),
    sun=("#F59E0B", 0.45),
    glow=("#FFFBEB", 0.55),
    moon=("#FFFFFF", 0.65),
    star=("#4338CA", 0.30),
    flash=("#FFFFFF", 0.35),
    page_tint=0.35,
)


def scene_style(dark: bool) -> SceneStyle:
    return SCENE_DARK if dark else SCENE_LIGHT


def tint(value: Tint) -> str:
    colour, alpha = value
    return ft.Colors.with_opacity(alpha, colour)


def mix(base: str, colour: str, amount: float) -> str:
    """`colour` laid over `base` at `amount` opacity, as a solid hex colour."""
    b = [int(base.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    c = [int(colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(x + amount * (y - x)):02X}" for x, y in zip(b, c, strict=True))


def page_tint(weather_colour: str, dark: bool) -> tuple[str, str]:
    """(top, bottom) of the page background: a soft wash of the weather's colour
    fading into the normal background. Text on the page is checked on the top."""
    background = DARK_BG if dark else LIGHT_BG
    return mix(background, weather_colour, scene_style(dark).page_tint), background


# Lightning: never more than one gentle flash in LIGHTNING_MIN_GAP seconds (far below
# the WCAG 2.3.1 limit of three flashes a second), never brighter than flash above.
LIGHTNING_MIN_GAP = 7.0
LIGHTNING_MAX_GAP = 14.0
LIGHTNING_RISE_MS = 140
LIGHTNING_FADE_MS = 700


# ---- Theme setting ---------------------------------------------------------------------------
# Saved under the "theme" preference. Older saves only contain dark/light.
DARK, LIGHT, SYSTEM = "dark", "light", "system"
THEME_CYCLE = {DARK: LIGHT, LIGHT: SYSTEM, SYSTEM: DARK}
THEME_ICONS = {DARK: ft.Icons.DARK_MODE_ROUNDED, LIGHT: ft.Icons.LIGHT_MODE_ROUNDED,
               SYSTEM: ft.Icons.BRIGHTNESS_AUTO_ROUNDED}
THEME_NAMES = {DARK: "Dark", LIGHT: "Light", SYSTEM: "System"}

# ---- Range bars and charts ---------------------------------------------------------------------
RANGE_COOL = "#60A5FA"  # min–max bar: cool end (fills, readable on both themes)
RANGE_WARM = "#F59E0B"  # min–max bar: warm end
STAR_COLOR = ft.Colors.AMBER_600  # favourites; always next to the word or a filled shape
RAIN = ft.Colors.TERTIARY  # rain figures and bars: the scheme picks the shade per theme
CHART_GRID = ft.Colors.with_opacity(0.12, ft.Colors.ON_SURFACE)
CHART_TEXT = ft.Colors.ON_SURFACE_VARIANT
CHART_HOVER = ft.Colors.with_opacity(0.07, ft.Colors.ON_SURFACE)
CHART_FILL_ALPHA = 0.32  # top of an area fill; it fades to transparent at the axis


def chart_color(tone: str, dark: bool = True) -> str:
    """Colour of a chart series by tone name ('primary', 'rain', 'warm'…). Theme
    tokens where the colour must change with the theme; `dark` is kept for callers
    that draw something theme-specific."""
    return {
        "primary": ft.Colors.PRIMARY,
        "muted": ft.Colors.ON_SURFACE_VARIANT,
        "rain": RAIN,
        "warm": RANGE_WARM,
        "cool": RANGE_COOL,
    }.get(tone, ft.Colors.PRIMARY)


# ---- Responsive layout ---------------------------------------------------------------------------
MOBILE_MAX = 640  # below: phone layout
DESKTOP_MIN = 1100  # from here: two columns
MIN_WIDTH = 288  # a 320 px phone minus its padding
TABLET_MAX_CONTENT = 760
DESKTOP_MAX_CONTENT = 1320
COLUMN_GAP = 24
SIDE_MIN, SIDE_MAX = 360, 460
MOBILE, TABLET, DESKTOP = "mobile", "tablet", "desktop"


@dataclass(frozen=True)
class Layout:
    mode: str  # MOBILE, TABLET or DESKTOP
    padding: float  # page edge to content
    content_width: float
    main_width: float  # the main column (= content width outside desktop)
    side_width: float | None = None  # desktop: forecast + details column
    stats_columns: int = 2
    hero_wide: bool = False  # hero laid out side by side instead of stacked

    @property
    def compact(self) -> bool:
        return self.mode == MOBILE


def compute_layout(page_width: float | None) -> Layout:
    """Phone (<640): one column, 16 px margins. Tablet (<1100): one centred column
    up to 760 px. Desktop: a main column (hero, hourly, charts) beside a side
    column (5-day forecast, details). A missing width is treated as a phone, the
    layout that can never overflow; the first resize event corrects it."""
    width = page_width or 0
    if width < MOBILE_MAX:
        padding = SPACE_L
        content = max(MIN_WIDTH, width - 2 * padding)
        return Layout(MOBILE, padding, content, content, None, 2, hero_wide=False)
    if width < DESKTOP_MIN:
        padding = SPACE_XL
        content = min(TABLET_MAX_CONTENT, width - 2 * padding)
        return Layout(TABLET, padding, content, content, None, 3 if content >= 600 else 2,
                      hero_wide=content >= 600)
    padding = SPACE_XXL
    content = min(DESKTOP_MAX_CONTENT, width - 2 * padding)
    side = min(SIDE_MAX, max(SIDE_MIN, round(content * 0.36)))
    return Layout(DESKTOP, padding, content, content - side - COLUMN_GAP, side, 2, hero_wide=True)


# ---- Severity chips (UV and air quality) -------------------------------------
# label -> (background, text). Text colour is whichever passes WCAG AA (4.5:1) on
# the background; tests/test_codes.py checks every pair.
LEVEL_COLORS: dict[str, tuple[str, str]] = {
    # UV (WHO)
    "Low": ("#2E7D32", "#FFFFFF"),
    "Moderate": ("#F9A825", "#000000"),
    "High": ("#EF6C00", "#000000"),
    "Very high": ("#C62828", "#FFFFFF"),
    "Extreme": ("#6A1B9A", "#FFFFFF"),
    # Air quality (US EPA); "Moderate" is shared with UV above
    "Good": ("#2E7D32", "#FFFFFF"),
    "Unhealthy for sensitive groups": ("#EF6C00", "#000000"),
    "Unhealthy": ("#C62828", "#FFFFFF"),
    "Very unhealthy": ("#6A1B9A", "#FFFFFF"),
    "Hazardous": ("#7E0023", "#FFFFFF"),
}


# ---- Chart geometry (pure, so it is unit-tested without drawing anything) ------
HOUR_TILE_WIDTH = 66
HOUR_TILE_GAP = 10
SPARK_HEIGHT = 44
SPARK_PAD = 6
RANGE_BAR_WIDTH = 96
RAIN_BAR_MAX = 18  # px for 100 %


def sparkline_points(values, step: float = HOUR_TILE_WIDTH + HOUR_TILE_GAP,
                     height: float = SPARK_HEIGHT, pad: float = SPARK_PAD):
    """One (x, y) per value, centred over each hourly tile; None where data is
    missing (the line breaks there). A flat series sits in the middle."""
    known = [v for v in values if v is not None]
    if not known:
        return [None] * len(values)
    lo, hi = min(known), max(known)
    span = hi - lo
    usable = height - 2 * pad
    points = []
    for i, v in enumerate(values):
        if v is None:
            points.append(None)
            continue
        y = height / 2 if span == 0 else pad + (hi - v) / span * usable  # higher = up
        points.append((i * step + HOUR_TILE_WIDTH / 2, y))
    return points


def range_bar(lo, hi, week_lo, week_hi, width: float = RANGE_BAR_WIDTH):
    """(left offset, length) of one day's min–max segment on the week's scale, or
    None if the day lacks either value. Always at least 4 px so it stays visible."""
    if lo is None or hi is None or week_lo is None or week_hi is None:
        return None
    lo, hi = min(lo, hi), max(lo, hi)
    span = week_hi - week_lo
    if span <= 0:
        return (0.0, float(width))
    left = (lo - week_lo) / span * width
    length = max(4.0, (hi - lo) / span * width)
    return (min(left, width - length), length)


def rain_bar_height(probability) -> float:
    if probability is None:
        return 0.0
    return max(0.0, min(100.0, float(probability))) / 100 * RAIN_BAR_MAX
