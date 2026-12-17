from __future__ import annotations

from datetime import timedelta
from pathlib import Path

# ---- Paths --------------------------------------------------------------------
PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
ASSETS_DIR = PROJECT_DIR / "assets"

# ---- Open-Meteo endpoints -------------------------------------------------------
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

REVERSE_GEOCODE_URL = "https://nominatim.openstreetmap.org/reverse"
APP_USER_AGENT = "YourNameWeatherDashboard/1.0 (Flet desktop/web app; on-demand reverse geocoding)"

# ---- Network --------------------------------------------------------------------
REQUEST_TIMEOUT = 10 

REQUEST_ATTEMPTS = 2
RETRY_DELAY = 0.6  
RETRY_STATUSES = frozenset({500, 502, 503, 504})

# ---- Forecast shape -----------------------------------------------------------------
FORECAST_DAYS = 5
HOURS_SHOWN = 24

# ---- Places ------------------------------------------------------------------------
DEFAULT_CITY = "Johannesburg"
QUICK_CITIES = ("Durban", "Cape Town", "Pretoria", "Johannesburg")
PLACE_CACHE_SIZE = 64 
SUGGESTION_COUNT = 5
SUGGESTION_MIN_CHARS = 2
FAVORITES_MAX = 8
COMPARE_MIN = 2  
COMPARE_MAX = 6 
RECENTS_MAX = 5

# ---- Air quality ----------------------------------------------------------------------------

AIR_QUALITY_CACHE_SECONDS = 30 * 60
AIR_QUALITY_CACHE_SIZE = 32

# ---- Device location ----------------------------------------------------------------

LOCATION_DECIMALS = 2
LOCATION_POSITION_TIMEOUT = 15 
LOCATION_PERMISSION_TIMEOUT = 120
LOCATION_CHECK_TIMEOUT = 10 
REVERSE_GEOCODE_ZOOM = 10 
CURRENT_LOCATION_NAME = "Current location"

# ---- Timing ---------------------------------------------------------------------------
AUTO_REFRESH_AFTER = timedelta(minutes=15)
AUTO_RETRY_AFTER = timedelta(minutes=5)
SUGGEST_DELAY = 0.3
TICK_SECONDS = 30
CITY_CACHE_TTL = AUTO_REFRESH_AFTER
CITY_CACHE_SIZE = 32 
CITY_FETCH_PARALLEL = 4 
PREFERENCES_TIMEOUT = 3

# ---- Saved forecast (instant / offline start) -----------------------------------------
CACHE_MAX_AGE = timedelta(hours=24) 
CACHE_CLOCK_SKEW = timedelta(minutes=10)

# ---- Preference keys --------------------------------------------------------------------
PREF_UNIT_SETTINGS = "unit_settings" 
PREF_LEGACY_UNITS = "units"
PREF_CITY = "city"
PREF_PLACE = "place"
PREF_FAVORITES = "favorites"
PREF_RECENTS = "recents"
PREF_THEME = "theme"
PREF_CHART = "chart" 
PREF_LAST_FORECAST = "last_forecast"
PREF_LOCATION_ENABLED = "location_enabled" 
PREF_LOCATION_CONSENT = "location_consent" 
PREF_VISUALS = "weather_visuals" 
