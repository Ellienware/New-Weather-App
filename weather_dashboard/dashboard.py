from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

import flet as ft

from .components import (
    AirQualityPanel,
    ComparisonDialog,
    CurrentWeatherCard,
    DailyForecastPanel,
    ErrorBanner,
    FavoritesPanel,
    HourlyForecastPanel,
    LabelledPlaceChips,
    LoadingSkeleton,
    PlaceChips,
    SearchBar,
    SuggestionList,
    TopBar,
    UnitSettingsDialog,
    WeatherChartsPanel,
    WeatherStatsGrid,
)
from .components.location import LocationButton, LocationConsentDialog, LocationSettings
from .components.shared import section, section_title, style_card
from .components.unit_settings import preset_summary
from .components.visual_settings import VisualSettings
from .components.weather_scene import ANIMATED, OFF, STILL, WeatherScene
from .config import (
    DEFAULT_CITY,
    PREF_CHART,
    PREF_THEME,
    PREF_VISUALS,
    QUICK_CITIES,
    SUGGEST_DELAY,
    TICK_SECONDS,
)
from .controllers import favorites as place_list
from .controllers.city_loader import CitySource, CityWeatherLoader
from .controllers.comparison import ComparisonController, Geocode
from .controllers.weather_controller import (
    ERROR,
    LOADING,
    READY,
    AppState,
    FetchAirQuality,
    FetchWeather,
    Locate,
    NamePlace,
    SearchPlaces,
    WeatherController,
)
from .errors import ErrorKind
from .models import LoadStatus, Place, WeatherData
from .presentation.air_quality import build_air_quality_view
from .presentation.charts import DEFAULT_CHART, ChartData, ChartKind, build_charts
from .presentation.city_summary import build_city_summary
from .presentation.comparison import build_comparison
from .presentation.weather_scene import scene_for
from .presentation.weather_view import build_weather_view
from .services.device_location import LocationSupport
from .services.preferences import Preferences
from .services.weather_cache import WeatherCache
from .theme import (
    COLUMN_GAP,
    DARK,
    DARK_BG,
    DESKTOP,
    LIGHT_BG,
    MOBILE_MAX,
    RADIUS_PILL,
    RADIUS_TILE,
    SECTION_GAP,
    SPACE_L,
    SPACE_XL,
    STAR_COLOR,
    SYSTEM,
    THEME_CYCLE,
    THEME_ICONS,
    THEME_NAMES,
    TOUCH_TARGET,
    compute_layout,
    page_tint,
)
from .utils.formatter import freshness
from .utils.unit_converter import IMPERIAL_UNITS, METRIC_UNITS, TemperatureUnit, UnitSettings, symbol
from .utils.weather_codes import palette_for_mood

log = logging.getLogger(__name__)

OpenSettings = Callable[[ErrorKind], Awaitable[bool]]
ReducedMotion = Callable[[], Awaitable[bool]]

MENU_UNITS, MENU_THEME = 0, 3
SNACK_WIDTH = 420
NOTICE_MS = 2600

ALT_SHORTCUTS = {
    "F": "on_open_favorites",
    "C": "on_open_comparison",
    "U": "on_toggle_units",
    "S": "on_open_settings",
    "T": "on_toggle_theme",
    "L": "on_use_location",
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WeatherDashboard:

    def __init__(
        self,
        page: ft.Page,
        *,
        fetch: FetchWeather,
        prefs: Preferences,
        fetch_air: FetchAirQuality | None = None,
        find_places: SearchPlaces | None = None,
        city_source: CitySource | None = None,
        geocode: Geocode | None = None,
        locate: Locate | None = None,
        name_place: NamePlace | None = None,
        location_support: LocationSupport | None = None,
        open_location_settings: OpenSettings | None = None,
        reduced_motion: ReducedMotion | None = None,
    ):
        self.page = page
        self.prefs = prefs
        self.location_support = location_support or LocationSupport(
            False, "Location isn't available on this device. Search for a city instead.")
        self._open_location_settings = open_location_settings
        self._reduced_motion = reduced_motion
        self.system_reduced_motion = False
        self.visuals = ANIMATED 

        self.clock: Callable[[], datetime] = _utc_now
        self.controller = WeatherController(
            fetch=fetch, on_change=self.render, prefs=self.prefs, fetch_air=fetch_air,
            search_places=find_places, clock=lambda: self.clock(),
            locate=locate if self.location_support.supported else None, name_place=name_place,
        )

        self.city_source = city_source or WeatherCache(fetch, clock=lambda: self.clock())
        self.city_loader = CityWeatherLoader(
            self.city_source, on_change=self.render_cities, clock=lambda: self.clock()
        )
        self.comparison = ComparisonController(self.city_loader, geocode, on_change=self.render_cities)
        self._geocode = geocode
        self._comparison_open = False
        self._charts: dict[ChartKind, ChartData] = {} 
        self._chart_kind = DEFAULT_CHART
        self._charts_open = False
        self._favorites_open = False
        self._scene = scene_for(None) 
        self._mood = "cloud"
        self.last_notice = "" 
        self.suggest_delay = SUGGEST_DELAY
        self._typing_id = 0 
        self.tick_seconds = TICK_SECONDS
        self._theme = DARK
        self._dark = True
        self._mode: str | None = None
        self._rendered: tuple[WeatherData, str] | None = None
        self._build()

    # ---- Construction -------------------------------------------------------
    def _build(self) -> None:
        page = self.page
        page.on_resize = self.on_resize
        page.on_keyboard_event = self.on_key
        page.on_platform_brightness_change = self.on_brightness_change

        rounded = ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=RADIUS_TILE),
            padding=ft.Padding.symmetric(horizontal=20, vertical=14),
        )
        self.search_bar = SearchBar(DEFAULT_CITY, self.on_search, rounded, on_change=self.on_query_change)
        self.suggestions = SuggestionList(self.on_pick, self.on_close_suggestions)
        self.chips = PlaceChips(QUICK_CITIES, self.on_pick)
        self.location_button = LocationButton(self.on_use_location)
        self.chips.set_leading([self.location_button.control])
        self.location_consent = LocationConsentDialog(
            on_allow=self.on_location_allow, on_search=self.on_location_search_instead,
            on_cancel=self.on_location_cancel,
        )
        self.location_consent.update(self.location_support.explanation)
        self.location_settings = LocationSettings(self.on_toggle_location)
        self.recents = LabelledPlaceChips(
            "Recent", PlaceChips((), self.on_pick, on_remove=self.on_forget_recent,
                                 icon=ft.Icons.HISTORY_ROUNDED)
        )
        self.banner = ErrorBanner(self.on_retry)
        self.skeleton = LoadingSkeleton()
        self.current_weather = CurrentWeatherCard(on_favorite=self.on_toggle_favorite)
        self.scene = WeatherScene()
        self.current_weather.set_background(self.scene.control)
        self.stats = WeatherStatsGrid()
        self.hourly = HourlyForecastPanel()
        self.daily = DailyForecastPanel(on_change=self.page.update)
        self.charts = WeatherChartsPanel(
            on_select=self.on_select_chart,
            on_expand=self.on_expand_charts,
            on_close=self.on_close_charts,
            on_dismiss=self.on_charts_dismissed,
        )
        self.stats_card = section(section_title("Today's details"), self.stats.control, "INSIGHTS")
        self.air = AirQualityPanel()
        self._air_rendered: tuple[Any, Any] | None = None


        self.loading = ft.ProgressBar(
            visible=False, bar_height=3, border_radius=2, semantics_label="Loading weather"
        )
        self.refresh_button = ft.IconButton(
            icon=ft.Icons.REFRESH_ROUNDED, on_click=self.on_refresh,
            tooltip="Refresh the weather (Ctrl+R)", width=TOUCH_TARGET, height=TOUCH_TARGET,
        )
    
        self.units_button = ft.TextButton(
            "°C", on_click=self.on_toggle_units, height=TOUCH_TARGET,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=RADIUS_PILL)),
        )
        self.settings_button = ft.IconButton(
            icon=ft.Icons.TUNE_ROUNDED, tooltip="Units & measurements (Alt+S)",
            on_click=self.on_open_settings,
            width=TOUCH_TARGET, height=TOUCH_TARGET,
        )
        self.visual_settings = VisualSettings(self.on_visuals_change)
        self.unit_settings = UnitSettingsDialog(
            on_change=self.on_unit_change, on_preset=self.on_unit_preset, on_close=self.on_close_settings,
            extras=(self.visual_settings.control, self.location_settings.control),
        )
        self.theme_button = ft.IconButton(icon=THEME_ICONS[DARK], on_click=self.on_toggle_theme,
                                          width=TOUCH_TARGET, height=TOUCH_TARGET)
        self.compare_button = ft.IconButton(
            icon=ft.Icons.COMPARE_ARROWS_ROUNDED, tooltip="Compare cities (Alt+C)",
            on_click=self.on_open_comparison, width=TOUCH_TARGET, height=TOUCH_TARGET,
        )
        self.favorites_button = ft.IconButton(
            icon=ft.Icons.STAR_BORDER_ROUNDED, selected_icon=ft.Icons.STAR_ROUNDED,
            selected_icon_color=STAR_COLOR, tooltip="Favourites (Alt+F)",
            on_click=self.on_open_favorites, width=TOUCH_TARGET, height=TOUCH_TARGET,
        )
        self.favorites_panel = FavoritesPanel(
            on_open=self.on_open_favorite,
            on_remove=self.on_remove_favorite,
            on_move=self.on_move_favorite,
            on_step=self.on_step_favorite,
            on_retry=self.on_retry_favorite,
            on_refresh=self.on_refresh_favorites,
            on_compare=self.on_compare_from_favorites,
            on_close=self.on_close_favorites,
        )

        self.drawer = ft.NavigationDrawer(
            controls=[self.favorites_panel.control],
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            on_dismiss=self.on_favorites_dismissed,
        )
        page.end_drawer = self.drawer
        self.comparison_dialog = ComparisonDialog(
            on_toggle=self.on_compare_toggle,
            on_add=self.on_compare_add if self._geocode is not None else None,
            on_retry=self.on_compare_retry,
            on_refresh=self.on_compare_refresh,
            on_close=self.on_close_comparison,
            on_dismiss=self.on_comparison_dismissed,
        )
        self.top_bar = TopBar(
            self.search_bar,
            actions=[self.refresh_button, self.units_button, self.compare_button,
                     self.favorites_button, self.settings_button, self.theme_button],
            compact_actions=[self.refresh_button, self.favorites_button],
            menu_items=[
                ("Switch to °F", ft.Icons.THERMOSTAT_ROUNDED, self.on_toggle_units),
                ("Compare cities", ft.Icons.COMPARE_ARROWS_ROUNDED, self.on_open_comparison),
                ("Units & measurements", ft.Icons.TUNE_ROUNDED, self.on_open_settings),
                ("Theme: Dark", THEME_ICONS[DARK], self.on_toggle_theme),
            ],
        )


        self.hourly_box = ft.Container(self.hourly.control, visible=False)
        self.right = ft.Column(spacing=SECTION_GAP, visible=False,
                               horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self.main = ft.Column(spacing=SECTION_GAP, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self.cards = [self.stats_card, self.hourly.control, self.daily.control, self.air.control,
                      self.charts.control]
        self.root = ft.Container(padding=ft.Padding.symmetric(vertical=SPACE_XL))
        self.apply_theme(DARK)
        self.apply_layout()

    # ---- Layout & theme -------------------------------------------------------
    def apply_layout(self) -> None:

        layout = compute_layout(self.page.width)
        self.layout = layout
        self.root.width = layout.content_width + 2 * layout.padding
        self.root.padding = ft.Padding.symmetric(horizontal=layout.padding, vertical=SPACE_XL)
        self.top_bar.compose(layout.mode)
        self.chips.set_scrolling(layout.compact)
        self.recents.chips.set_scrolling(layout.compact)
        self.current_weather.set_wide(layout.hero_wide)
        self.stats.set_columns(layout.stats_columns)
        self.air.set_columns(2 if layout.compact else 3)
        side = layout.side_width or layout.content_width
        self.daily.set_width(side)
        self.charts.set_width(layout.main_width, self.page.width)
        self.drawer_width = min(400, (self.page.width or 400) - 40)
        if layout.mode != self._mode:
            self._mode = layout.mode
            header = [self.top_bar.control, self.loading, self.suggestions.control,
                      self.chips.control, self.recents.control, self.banner.control]
            if layout.mode == DESKTOP:
                self.right.controls = [self.daily.control, self.stats_card]
                self.main.controls = [self.skeleton.control, self.current_weather.control,
                                      self.hourly_box, self.air.control, self.charts.control]
                body: ft.Control = ft.Row(
                    [ft.Container(self.main, expand=True), ft.Container(self.right, width=layout.side_width)],
                    spacing=COLUMN_GAP,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                )
            else:
                self.right.controls = [self.stats_card, self.daily.control]
                self.main.controls = [self.skeleton.control, self.current_weather.control,
                                      self.hourly_box, self.right, self.air.control, self.charts.control]
                body = self.main
            self.body = body
            self.root.content = ft.Column(
                [*header, body], spacing=SPACE_L, horizontal_alignment=ft.CrossAxisAlignment.STRETCH
            )
        elif layout.mode == DESKTOP:
            self.body.controls[1].width = layout.side_width
        self.render_charts()

    def apply_theme(self, mode: str) -> None:
        mode = mode if mode in THEME_CYCLE else DARK
        self._theme = mode
        if mode == SYSTEM:
            self.page.theme_mode = ft.ThemeMode.SYSTEM
            dark = self.page.platform_brightness == ft.Brightness.DARK
        else:
            dark = mode == DARK
            self.page.theme_mode = ft.ThemeMode.DARK if dark else ft.ThemeMode.LIGHT
        self._dark = dark
        self.page.bgcolor = DARK_BG if dark else LIGHT_BG

        self.current_weather.set_dark(dark)
        self.render_scene()
        for container in self.cards:
            style_card(container, dark)
        self.render_charts()
        self.theme_button.icon = THEME_ICONS[mode]
        following = THEME_NAMES[THEME_CYCLE[mode]]
        self.theme_button.tooltip = f"Theme: {THEME_NAMES[mode]} (switch to {following}, Alt+T)"
        self.top_bar.set_menu_label(MENU_THEME, f"Theme: {THEME_NAMES[mode]}")

    # ---- Rendering --------------------------------------------------------------
    def render(self, state: AppState) -> None:
        loading = state.status == LOADING
        forecast = state.forecast
        self.loading.visible = loading
        self.refresh_button.disabled = loading
        self.search_bar.set_busy(loading)
        show_skeleton = loading and forecast is None
        if show_skeleton and not self.skeleton.control.visible:
            self.skeleton.control.visible = True
            if self.motion:
                self.page.run_task(self.skeleton.pulse)
        self.skeleton.control.visible = show_skeleton
        self.banner.update(state.error if state.status == ERROR else None)
        self.current_weather.set_loading(loading)
        self.current_weather.set_cached(state.from_cache)
        self.current_weather.set_device_location(state.on_device_location)
        self.render_units(state.units)
        self.render_location(state)
        self.render_places(state)

        if forecast is None:
            self.current_weather.control.visible = False
            self.right.visible = False
            self.hourly_box.visible = False
            self._rendered = None
            self._charts = {}
        else:
            if not self._is_rendered(forecast, state.units):
                view = build_weather_view(forecast, state.units, now_utc=self.clock())
                self.current_weather.update(view)
                self._scene = view.scene
                self._mood = view.mood
                self.render_scene()
                self.stats.update(view)
                self.hourly.update(view.hourly)
                self.daily.update(view.daily)
                self._charts = build_charts(forecast, state.units)
                self._rendered = (forecast, state.units)
                self.city_loader.adopt(forecast) 
            self.right.visible = True
            self.hourly_box.visible = True
        self.render_air(state)
        self.update_freshness()
        self.render_charts()
        self.render_cities(update_page=False)
        self.page.update()

    def render_air(self, state: AppState) -> None:

        air = state.forecast.air_quality if state.forecast else None
        status = state.air_status if state.forecast else LoadStatus.IDLE
        if (air, status) == self._air_rendered:
            return
        self._air_rendered = (air, status)
        self.air.update(build_air_quality_view(air) if air else None, status)

    def render_charts(self) -> None:

        state = self.controller.state
        error = str(state.error) if state.status == ERROR and state.error else None
        self.charts.update(
            self._charts,
            self._chart_kind,
            dark=self._dark,
            loading=state.status == LOADING,
            error=error,
            visible=bool(self._charts) or state.status in (LOADING, ERROR),
        )

    # ---- Weather visuals ---------------------------------------------------------------------
    @property
    def scene_mode(self) -> str:

        if self.visuals == ANIMATED and self.system_reduced_motion:
            return STILL
        return self.visuals

    @property
    def motion(self) -> bool:
        return self.scene_mode == ANIMATED

    def render_scene(self) -> None:

        if not hasattr(self, "scene"):
            return  # still constructing
        mode = self.scene_mode
        self.scene.set_mode(mode)
        self.scene.show(self._scene, self._dark)
        self.current_weather.set_motion(self.motion)
        self.visual_settings.update(self.visuals, self.system_reduced_motion)
        if mode == OFF or self.controller.state.forecast is None:
            self.page.decoration = None
            return
        top, bottom = page_tint(palette_for_mood(self._mood, self._dark)[0], self._dark)
        self.page.decoration = ft.BoxDecoration(gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_CENTER, end=ft.Alignment.BOTTOM_CENTER,
            colors=[top, bottom], stops=[0, 0.6],
        ))

    async def on_visuals_change(self, mode: str) -> None:
        self.visuals = mode if mode in (ANIMATED, STILL, OFF) else ANIMATED
        self.render_scene()
        self.page.update()
        await self.prefs.set(PREF_VISUALS, self.visuals)

    async def _detect_reduced_motion(self) -> bool:
        if self._reduced_motion is None:
            return False
        try:
            return bool(await asyncio.wait_for(self._reduced_motion(), 3))
        except Exception: 
            return False

    def render_location(self, state: AppState) -> None:

        support = self.location_support
        self.location_button.update(
            visible=support.supported and state.location_enabled and self.controller.can_locate,
            busy=state.locating,
        )
        self.location_settings.update(state.location_enabled, support.supported, support.explanation)
        error = state.error if state.status == ERROR else None
        if error is not None and error.is_location:
            fixable = error.kind in (ErrorKind.LOCATION_BLOCKED, ErrorKind.LOCATION_OFF)
            if fixable and support.can_open_settings and self._open_location_settings is not None:
                self.banner.set_action("Open settings", ft.Icons.SETTINGS_ROUNDED,
                                       self.on_open_device_settings)
            elif error.kind == ErrorKind.LOCATION_DISABLED:
                self.banner.set_action("Settings", ft.Icons.TUNE_ROUNDED, self.on_open_settings)
            else:
                self.banner.set_action("Search instead", ft.Icons.SEARCH_ROUNDED,
                                       self.on_location_search_instead)
        else:
            self.banner.set_action(None)

    def update_freshness(self) -> None:
        forecast = self.controller.state.forecast
        if forecast is not None:
            self.current_weather.set_freshness(freshness(forecast.fetched_at, self.clock()))

    async def tick(self) -> None:

        self.update_freshness()
        self.page.update()
        await self.controller.auto_refresh()
        await self.load_favorites() 

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(self.tick_seconds)
            try:
                await self.tick()
            except Exception: 
                log.exception("tick failed")

    @staticmethod
    def _quick_toggle_target(units: UnitSettings) -> UnitSettings:

        return IMPERIAL_UNITS if units.temperature == TemperatureUnit.CELSIUS else METRIC_UNITS

    def render_units(self, units: UnitSettings) -> None:

        self.units_button.content = symbol(units.temperature)
        target = self._quick_toggle_target(units)
        name = "imperial" if target == IMPERIAL_UNITS else "metric"
        self.units_button.tooltip = f"Switch to {name} units ({preset_summary(target)}, Alt+U)"
        self.top_bar.set_menu_label(MENU_UNITS, f"Switch to {name} units ({symbol(target.temperature)})")
        self.unit_settings.update(units)

    def render_places(self, state: AppState) -> None:

        self.suggestions.update(state.suggestions)
        if state.favorites:
            self.chips.update(state.favorites, icon=ft.Icons.STAR_ROUNDED)
        else:
            self.chips.update(QUICK_CITIES, icon=ft.Icons.PLACE_ROUNDED)
        count = len(state.favorites)
        self.favorites_button.selected = bool(count)
        self.favorites_button.badge = (
            ft.Badge(label=str(count), bgcolor=ft.Colors.PRIMARY, text_color=ft.Colors.ON_PRIMARY)
            if count else None
        )
        self.favorites_button.tooltip = f"Favourites ({count}) (Alt+F)" if count else "Favourites (Alt+F)"
  
        current = state.forecast.place if state.forecast else None
        self.recents.update(
            p for p in state.recents
            if not state.is_favorite(p) and (current is None or p.key != current.key)
        )
        self.current_weather.set_favorite(state.is_favorite(current), can_add=not state.favorites_full)

    def render_cities(self, update_page: bool = True) -> None:

        state = self.controller.state
        favorites = state.favorites
 
        views = tuple(
            build_city_summary(replace(self.city_loader.entry(p), place=p), state.units) for p in favorites
        )
        self.favorites_panel.update(favorites, views)
        if self._comparison_open:
            self.comparison_dialog.update(
                self.comparison_candidates(),
                self.comparison.selected,
                build_comparison(self.comparison.entries(), state.units),
                self.comparison.message,
                self.comparison.adding,
            )
        if update_page:
            self.page.update()

    def comparison_candidates(self) -> tuple[Place, ...]:

        state = self.controller.state
        current = (state.forecast.place,) if state.forecast else ()
        return place_list.unique((*current, *state.favorites, *state.recents))

    def _is_rendered(self, forecast: WeatherData, units: str) -> bool:
        return (
            self._rendered is not None
            and self._rendered[0] is forecast
            and self._rendered[1] == units
        )

    # ---- Events -----------------------------------------------------------------
    async def start(self) -> None:

        self.apply_theme(await self.prefs.get(PREF_THEME, DARK))  
        saved_visuals = await self.prefs.get(PREF_VISUALS)
        self.visuals = saved_visuals if saved_visuals in (ANIMATED, STILL, OFF) else ANIMATED
        self.system_reduced_motion = await self._detect_reduced_motion()
        self.render_scene()
        saved_chart = await self.prefs.get(PREF_CHART)
        if saved_chart in {kind.value for kind in ChartKind}:
            self._chart_kind = ChartKind(saved_chart)
        city = await self.controller.restore()
        self.search_bar.value = city
        self.render(self.controller.state)
        self.page.run_task(self.scene.run, self.page)  
        if self.tick_seconds:
            self.page.run_task(self._tick) 
        await self.controller.load_initial()
        await self.load_favorites()

    async def load_favorites(self, force: bool = False) -> None:
       
        await self.city_loader.load(self.controller.state.favorites, force=force)

    async def on_search(self, e: Any) -> None:
        self._typing_id += 1 
        await self.controller.search(self.search_bar.value)

    async def on_pick(self, item: str | Place) -> None:
      
        self._typing_id += 1
        if isinstance(item, Place):
            self.search_bar.value = item.name
            await self.controller.open_place(item)
        else:
            self.search_bar.value = item
            await self.controller.search(item)

    async def on_query_change(self, e: Any) -> None:
        self._typing_id += 1
        typing_id = self._typing_id
        await asyncio.sleep(self.suggest_delay)
        if typing_id == self._typing_id: 
            await self.controller.suggest(self.search_bar.value)

    async def on_close_suggestions(self, e: Any) -> None:
        self._typing_id += 1
        self.controller.clear_suggestions()

    async def on_toggle_favorite(self, e: Any) -> None:
        state = self.controller.state
        place = state.forecast.place if state.forecast else None
        saved = await self.controller.toggle_favorite()
        if place is not None:
            if saved:
                self.notify(f"Saved {place.name} to favourites", ft.Icons.STAR_ROUNDED)
            else:
                self.notify(f"Removed {place.name} from favourites", ft.Icons.STAR_BORDER_ROUNDED)
        await self.load_favorites()

    # ---- Feedback -------------------------------------------------------------------------
    def notify(self, message: str, icon: ft.IconData = ft.Icons.CHECK_CIRCLE_ROUNDED) -> None:

        self.last_notice = message
        width = self.page.width or 0
        self.page.show_dialog(ft.SnackBar(
            content=ft.Row([ft.Icon(icon, size=18, color=ft.Colors.ON_INVERSE_SURFACE),
                            ft.Text(message, color=ft.Colors.ON_INVERSE_SURFACE)], spacing=10),
            behavior=ft.SnackBarBehavior.FLOATING,
            width=SNACK_WIDTH if width >= MOBILE_MAX else None,
            duration=NOTICE_MS,
            show_close_icon=True,
        ))

    # ---- Favourites drawer ----------------------------------------------------------------
    async def on_open_favorites(self, e: Any) -> None:
        self._favorites_open = True
        self.drawer.width = self.drawer_width
        self.render_cities()
        await self.page.show_end_drawer()
        await self.load_favorites()

    async def on_close_favorites(self, e: Any) -> None:
        self._favorites_open = False
        await self.page.close_end_drawer()

    async def on_favorites_dismissed(self, e: Any) -> None:
        self._favorites_open = False

    async def on_open_favorite(self, place: Place) -> None:
    
        if self._favorites_open:
            await self.on_close_favorites(None)
        await self.on_pick(place)

    async def on_compare_from_favorites(self, e: Any) -> None:
        if self._favorites_open:
            await self.on_close_favorites(None)
        await self.on_open_comparison(e)

    async def on_remove_favorite(self, place: Place) -> None:
        await self.controller.remove_favorite(place)
        self.city_loader.forget(keep=(*self.controller.state.favorites, *self.comparison.selected))
        self.render_cities()
        self.notify(f"Removed {place.name} from favourites", ft.Icons.STAR_BORDER_ROUNDED)

    async def on_move_favorite(self, old_index: int, new_index: int) -> None:
        await self.controller.move_favorite(old_index, new_index)

    async def on_step_favorite(self, place: Place, step: int) -> None:
        await self.controller.move_favorite_by(place, step)

    async def on_retry_favorite(self, place: Place) -> None:
        await self.city_loader.load([place], force=True)

    async def on_refresh_favorites(self, e: Any) -> None:
        await self.load_favorites(force=True)

    # ---- Comparison ----------------------------------------------------------------------
    async def on_open_comparison(self, e: Any) -> None:
        state = self.controller.state
        current = (state.forecast.place,) if state.forecast else ()
        self._comparison_open = True
        self.comparison_dialog.set_width(self.page.width)
        self.page.show_dialog(self.comparison_dialog.control)
        await self.comparison.start((*current, *state.favorites))

    async def on_close_comparison(self, e: Any) -> None:
        self._comparison_open = False
        self.page.pop_dialog()

    async def on_comparison_dismissed(self, e: Any) -> None:
        self._comparison_open = False 

    async def on_compare_toggle(self, place: Place) -> None:
        await self.comparison.toggle(place)

    async def on_compare_add(self, name: str) -> None:
        await self.comparison.add_city(name)

    async def on_compare_retry(self, place: Place) -> None:
        await self.comparison.retry(place)

    async def on_compare_refresh(self, e: Any) -> None:
        await self.comparison.refresh()

    # ---- Charts --------------------------------------------------------------------------
    async def on_select_chart(self, kind: ChartKind) -> None:
        if kind is self._chart_kind:
            return
        self._chart_kind = kind
        self.render_charts()
        self.page.update()
        await self.prefs.set(PREF_CHART, kind.value)

    async def on_expand_charts(self, e: Any) -> None:
        if not self._charts:
            return
        self._charts_open = True
        self.render_charts()
        self.page.show_dialog(self.charts.dialog)

    async def on_close_charts(self, e: Any) -> None:
        self._charts_open = False
        self.page.pop_dialog()

    async def on_charts_dismissed(self, e: Any) -> None:
        self._charts_open = False

    # ---- Current location ------------------------------------------------------------------
    async def on_use_location(self, e: Any) -> None:

        state = self.controller.state
        if state.locating or not self.location_support.supported or not state.location_enabled:
            return
        if not state.location_consent:
            self.page.show_dialog(self.location_consent.control)
            return
        await self._locate()

    async def _locate(self) -> None:
        self._typing_id += 1 
        await self.controller.use_current_location()
        state = self.controller.state
        if state.on_device_location and state.forecast is not None and state.status == READY:
            self.search_bar.value = state.forecast.place.name
            self.notify(f"Showing the weather for your location: {state.forecast.place.label}",
                        ft.Icons.NEAR_ME_ROUNDED)
            self.page.update()

    async def on_location_allow(self, e: Any) -> None:
        self.page.pop_dialog()
        await self.controller.give_location_consent()
        await self._locate()

    async def on_location_cancel(self, e: Any) -> None:
        self.page.pop_dialog()

    async def on_location_search_instead(self, e: Any) -> None:
    
        if self._is_dialog_open(self.location_consent.control):
            self.page.pop_dialog()
        self.controller.clear_suggestions()
        await self.search_bar.field.focus()

    def _is_dialog_open(self, dialog: ft.AlertDialog) -> bool:
        return bool(getattr(dialog, "open", False))

    async def on_open_device_settings(self, e: Any) -> None:
        error = self.controller.state.error
        if self._open_location_settings is not None and error is not None:
            if not await self._open_location_settings(error.kind):
                self.notify("Couldn't open the settings. Open them from your device instead.",
                            ft.Icons.INFO_OUTLINE_ROUNDED)

    async def on_toggle_location(self, enabled: bool) -> None:
        await self.controller.set_location_enabled(enabled)
        self.notify("Location is on" if enabled else "Location is off. Nothing is requested or used.",
                    ft.Icons.MY_LOCATION_ROUNDED if enabled else ft.Icons.LOCATION_DISABLED_ROUNDED)

    async def on_forget_recent(self, place: Place) -> None:
        await self.controller.forget_recent(place)

    async def on_refresh(self, e: Any) -> None:
        await self.controller.refresh()
        if self.controller.state.status == READY:
            self.notify("Weather updated", ft.Icons.REFRESH_ROUNDED)

    async def on_retry(self, e: Any) -> None:
        await self.controller.retry()

    async def on_toggle_units(self, e: Any) -> None:
        target = self._quick_toggle_target(self.controller.state.units)
        await self.controller.set_units(target)
        name = "Imperial" if target == IMPERIAL_UNITS else "Metric"
        self.notify(f"{name} units: {preset_summary(target)}", ft.Icons.STRAIGHTEN_ROUNDED)

    async def on_open_settings(self, e: Any) -> None:
        self.unit_settings.update(self.controller.state.units)
        self.page.show_dialog(self.unit_settings.control)

    async def on_close_settings(self, e: Any) -> None:
        self.page.pop_dialog()

    async def on_unit_change(self, measurement: str, unit: str) -> None:
        await self.controller.change_unit(measurement, unit)

    async def on_unit_preset(self, units: UnitSettings) -> None:
        await self.controller.set_units(units)

    async def on_toggle_theme(self, e: Any) -> None:
       
        self.apply_theme(THEME_CYCLE[self._theme])
        self.notify(f"{THEME_NAMES[self._theme]} theme", THEME_ICONS[self._theme])
        self.page.update()
        await self.prefs.set(PREF_THEME, self._theme)

    def on_brightness_change(self, e: Any) -> None:
        if self._theme == SYSTEM: 
            self.apply_theme(SYSTEM)
            self.page.update()

    async def on_key(self, e: Any) -> None:

        key = (e.key or "").upper()
        command = e.ctrl or e.meta
        if command and key == "R" or key == "F5":
            await self.on_refresh(e)
        elif key in ("/", "SLASH") and not (command or e.alt) or command and key == "K":
            await self.search_bar.field.focus()
        elif key == "ESCAPE":
            if self._favorites_open:
                await self.on_close_favorites(e)
            await self.on_close_suggestions(e)
        elif e.alt and key in ALT_SHORTCUTS:
            await getattr(self, ALT_SHORTCUTS[key])(e)

    def on_resize(self, e: Any) -> None:
        self.apply_layout()
        self.page.update()
