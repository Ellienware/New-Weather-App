# Weather Dashboard (Flet)

A live weather app built with [Flet](https://flet.dev) and the free
[Open-Meteo](https://open-meteo.com) API (no API key needed).

## Design
- A clean, card-based layout with one design system (`theme.py`): a spacing,
  radius and type scale, rounded Material icons, soft gradients and shadows used
  sparingly (light theme only; borders separate cards in the dark theme)
- Hand-tuned light and dark colour schemes. Every text, icon, card, border, chart
  and control reads its colour from the theme, so switching (or following the OS)
  re-colours the whole app; `tests/test_theme.py` checks every text colour against
  WCAG AA in both themes and that no component hard-codes a colour
- The hero card's gradient follows the weather (sunny, cloudy, rain, snow, storm,
  night): deep colours with white text in the dark theme, soft pastels with dark
  text in the light one. Its changes animate
- Desktop (≥ 1100 px): a top bar with brand, search and actions; a main column with
  the hero, the hourly strip and the charts; a side column with the 5-day forecast
  and today's details
- Tablet (640–1099 px): one centred column, search on its own row, 3-column details
- Phone (< 640 px): margins of 16 px, a two-row top bar (the most used actions plus
  a ⋮ menu for the rest), a full-width search, chips and hourly tiles that scroll
  sideways, a stacked hero and 2-column details. Nothing is wider than the screen
  (the 5-day rows size their bars to fit, down to 320 px phones) and every button
  is at least 48 × 48 px
- Weather visuals: the current-weather card comes alive with the conditions: a slowly
  turning sun and warm glow, drifting clouds, falling rain or snow, drifting mist,
  a moon and twinkling stars at night, and soft, rare lightning in storms. The top of
  the page takes on the weather's colour. Settings → Weather visuals: Animated,
  Still or Off; the device's reduce-motion setting is respected. See
  [Weather visuals](#weather-visuals)
- Favourites live in a side drawer (★ in the top bar, with a count), and appear as
  quick-pick chips, so they are one tap away without taking space on the screen
- Feedback: a loading bar under the top bar, a pulsing skeleton on first load, a
  busy Search button, hover states on tiles, rows and cards, and short
  confirmations for refreshing, saving or removing favourites, units and theme
- Accessibility: keyboard shortcuts (below), visible focus, names for every icon
  button, screen-reader labels for the weather card and icons, errors announced as
  they appear, and nothing told by colour alone (conditions have distinct icons
  and words, rain has a drop icon, levels are written out, "Now" is labelled)

## Features
- Search any city, or tap a quick-pick chip; Enter also searches (best match)
- "Use my current location" (the first chip, or Alt+L): the weather where you are,
  with the place name found for you ("Cape Town, Western Cape, South Africa") and a
  "Your location" badge. See [Location](#location) for platforms and privacy
- Suggestions while you type show the province/state and country, so you can pick
  London, Ontario rather than London, England; the exact place is then remembered
- Star a place to make it a favourite (up to 8; the same location is never saved
  twice). The favourites drawer shows compact cards (icon, temperature, condition,
  today's high/low); tap a card to open the city, drag the handle to reorder, or use
  ⋮ for Move up/down, Try again and Remove. Order is remembered.
  Your last 5 places appear under "Recent" (✕ removes one)
- Compare 2–6 cities side by side (the ⇄ header button or "Compare" in Favourites):
  temperature, feels-like, today's high/low, humidity, wind, rain today and max UV,
  in your chosen units, with ▲/▼ marking the highest and lowest and a "Difference"
  column. Pick from the city on screen, favourites and recents, or add any city by
  name. Each city loads (or fails, with its own retry) independently
- Weather for favourites and comparisons is cached for 15 minutes and shared, so
  opening the comparison or ticking cities on and off costs no extra requests;
  a city that keeps failing is retried at most every 5 minutes
- Current conditions: temperature, feels-like, humidity, wind with a direction arrow,
  gusts, pressure, rain in the last hour, cloud cover, visibility, dew point, UV index
- Air quality section: US AQI (EPA) with its category (Good … Hazardous), a scale,
  general guidance, PM2.5, PM10, O3, NO2, CO and SO2 with units and their own
  sub-indices, the worst hour of the next 24, and pollen where it's forecast (Europe);
  UV and AQI get colour-coded level chips (Low … Extreme, Good … Hazardous)
- Today's high/low, rain chance, sunrise and sunset (in the city's local time);
  "Updated 10:45 · 3 min ago" keeps counting without re-downloading
- Charts of the real Open-Meteo forecast, one at a time so the screen stays calm:
  next-24-hours temperature, feels-like vs actual temperature, chance of rain, wind
  speed with gusts, and 5-day highs and lows. Pick one with the chips (the choice is
  remembered) or expand it (⤢) into a large dialog. Hover or long-press any hour or
  day for a tooltip; highs, lows and peaks are labelled, and a one-line summary
  ("High 25°C at 14:00 · Low 12°C at 01:00") sits above each chart. Charts use your
  units, follow the theme, resize with the window, mark midnight with the new day's
  name, and show loading, "no data" and error states. Hours missing from the
  forecast are left as gaps, never filled in
- Hourly forecast (next 24 hours) with a temperature line and rain-chance bars
- 5-day forecast with min–max bars on a shared scale; tap a day for sunrise/sunset,
  UV, rain total, max wind and daylight
- Units, chosen per measurement in the ⚙ Units dialog (the tune icon in the header):
  temperature °C/°F · wind km/h, mph or m/s · rain mm/in · pressure hPa/inHg ·
  visibility km/mi. Changes apply instantly everywhere, with no new download (data is
  kept in metric and converted for display), and are remembered between runs.
  Defaults are metric; Metric/Imperial presets are one tap, and the °C/°F header button
  switches between those two presets
- Day and night icons; the main card's colours follow the weather. Its text, the
  level chips and the rain figures (in both themes) meet WCAG AA contrast
- Theme: dark → light → system (follows your OS live); city, units and theme are
  remembered between runs
- Keyboard: Tab / Shift+Tab move between controls · Ctrl/Cmd+R or F5 refresh ·
  `/` or Ctrl/Cmd+K search · Esc hides suggestions or closes the drawer · Alt+F
  favourites · Alt+C compare · Alt+U metric/imperial · Alt+S settings · Alt+T theme ·
  Alt+L my location
- Refresh button, and a Retry button on recoverable errors
- Instant start: the last forecast (up to 24 h old) is shown straight away, marked
  "Saved forecast", while fresh data loads. Offline? You still see it, with Retry.
  The hourly list starts at the real current hour and past days are dropped.
- Auto-refresh every 15 minutes; network/timeout errors are retried quietly every
  5 minutes (never "city not found" or an empty search)
- Clear, specific errors: no internet, timeout, city not found, rate limit, API error,
  unexpected data. Missing optional data shows "—" instead of breaking the screen.

## Run it
Needs Python 3.10 or newer.
```bash
python3 -m venv .venv
source .venv/bin/activate       
pip install -r requirements.txt
python main.py               
```

Logging (only the app's own messages; Flet's are left alone):

| Variable | Effect |
|---|---|
| *(none)* | warnings and errors only |
| `WEATHER_DEBUG=1` | debug output in the terminal, including raw API responses |
| `WEATHER_LOG_FILE=weather.log` | also write to a rotating file (1 MB × 3) |

## Run the tests and the linter
```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
ruff check .
```
No internet or Flet window needed: network calls are mocked and the UI tests
build the real Flet controls against a stand-in page.

### Manual checks before a release
The automated tests can't look at the screen, so once per release, on desktop
(`python main.py`) and in the browser (`flet run --web main.py`):
1. Type "Lon": the list shows London, England and London, Ontario; pick Ontario.
2. Star it; restart the app: Ontario reopens and its card replaces the quick picks.
   Star two more cities, drag one to the top, restart: the order is kept.
3. Toggle °C/°F and dark → light → system; every card, chart and dialog follows.
   Resize from a wide window down to a phone width: three layouts, no sideways
   scrolling of the page, tap targets stay large. Tab through the controls.
4. Tap a day in the 5-day list; it opens, and closes again on a second tap.
5. Charts: switch through all five, hover a few hours (tooltips match the hourly
   tiles), expand one, switch to °F/mph and back, and narrow the window: labels
   thin out instead of overlapping. Restart: the last chart picked is shown.
6. Open Compare: the table fits or scrolls sideways; add "Tokyo" by name; ▲/▼
   marks are on the right cells; switch to °F and the table follows.
7. Location (browser on https or localhost, and a phone build): press "Use my current
   location", read the explanation, Continue, allow: your city appears with "Your
   location". Restart: the app opens your last *searched* city and asks nothing.
   Deny in the browser: the blocked message and "Search instead". Turn Location off
   in Settings: the button disappears.
8. Turn the network off and restart: the saved forecast appears with "Saved
   forecast" and a readable Retry; turn it back on and press Retry.

## Project structure
```
nelisa_dlalisa_weather_dashboard/
├── main.py                        # composition root: logging, services, page, dashboard
├── weather_dashboard/
│   ├── config.py                  # every constant + paths (built from this file's location)
│   ├── errors.py                  # WeatherError + ErrorKind (user-safe messages)
│   ├── logging_config.py          # WEATHER_DEBUG / WEATHER_LOG_FILE
│   ├── models/
│   │   ├── location.py            # Place, Coordinates (rounded to ~1 km)
│   │   ├── city_weather.py        # CityWeather + LoadStatus (one city's load state)
│   │   └── weather.py             # CurrentWeather, HourlyForecast, DailyForecast,
│   │                              # AirQuality, WeatherData
│   ├── utils/
│   │   ├── weather_codes.py       # WMO code -> description, icon, card colours
│   │   ├── unit_converter.py      # unit enums, UnitSettings, conversions, half-up rounding
│   │   └── formatter.py           # numbers -> display strings ("—" when missing)
│   ├── services/
│   │   ├── http_client.py         # requests + retry + error translation (injectable)
│   │   ├── parsers.py             # Open-Meteo JSON -> models (pure)
│   │   ├── geocoding_service.py   # GeocodingService: best match, suggestions, cache
│   │   ├── weather_service.py     # WeatherService: forecast for a name or a Place
│   │   ├── air_quality_service.py # AirQualityService: one request, 30-min cache per place
│   │   ├── forecast_cache.py      # last forecast saved for instant/offline start
│   │   ├── weather_cache.py       # WeatherCache: 15-min TTL, LRU, shared requests
│   │   ├── device_location.py     # DeviceLocator (flet-geolocator), platform support
│   │   ├── reverse_geocoding_service.py  # coordinates -> place name (Nominatim)
│   │   └── preferences.py         # SharedPreferences with in-memory fallback
│   ├── presentation/
│   │   ├── weather_view.py        # WeatherData -> WeatherView (strings for the UI)
│   │   ├── air_quality.py         # AirQuality -> AirQualityView: categories, guidance, units
│   │   ├── city_summary.py        # one city -> favourite card strings
│   │   ├── charts.py              # forecast -> ChartData (values, labels, tooltips, axes)
│   │   ├── weather_scene.py       # weather code -> Scene (effects, intensity), particles
│   │   ├── chart_geometry.py      # pixel positions: slots, axis mapping, label thinning
│   │   └── comparison.py          # cities -> comparison table (extremes, differences)
│   ├── controllers/
│   │   ├── weather_controller.py  # app state + behaviour; no Flet, no direct I/O
│   │   ├── favorites.py           # add/remove/move without duplicates (pure)
│   │   ├── city_loader.py         # CityWeatherLoader: many cities, independent states
│   │   └── comparison.py          # ComparisonController: selection, add by name
│   ├── theme.py                   # design system: tokens, colour schemes, layouts
│   ├── components/
│   │   ├── current_weather.py     # CurrentWeatherCard
│   │   ├── weather_stats.py       # WeatherStatsGrid (statistics tiles)
│   │   ├── air_quality_panel.py   # AirQualityPanel: the air-quality section
│   │   ├── hourly_forecast.py     # HourlyForecastPanel
│   │   ├── daily_forecast.py      # DailyForecastPanel
│   │   ├── top_bar.py             # TopBar: brand, search, actions (⋮ menu on phones)
│   │   ├── location.py            # location button, explanation dialog, settings
│   │   ├── weather_scene.py       # WeatherScene: animated effects behind the hero
│   │   ├── visual_settings.py     # Settings: Animated / Still / Off
│   │   ├── search_bar.py          # SearchBar, SuggestionList
│   │   ├── unit_settings.py       # UnitSettingsDialog (units per measurement + presets)
│   │   ├── favorites_panel.py     # FavoritesPanel: reorderable cards (side drawer)
│   │   ├── weather_charts.py      # WeatherChartsPanel: canvas charts, switcher, dialog
│   │   ├── comparison_dialog.py   # ComparisonDialog: city chips + comparison table
│   │   ├── place_chips.py         # quick picks / recents
│   │   ├── error_message.py       # ErrorBanner
│   │   ├── loading_skeleton.py    # LoadingSkeleton
│   │   └── shared.py              # cards, section headers, hover, level chip
│   └── dashboard.py               # WeatherDashboard: layout, rendering, events
├── tests/                         # 591 tests, one file per module + architecture checks
├── assets/
├── requirements.txt               # flet, requests
├── requirements-dev.txt           # + ruff
└── pyproject.toml                 # ruff settings
```

## Architecture
Each layer imports only from the layers above it, so there are no import cycles
(`tests/test_architecture.py` enforces this, plus: only `http_client.py` uses
`requests`, and Flet is used only by the UI and the preferences store).

| Layer | Knows about | Never touches |
|---|---|---|
| `config`, `errors` | nothing | — |
| `utils`, `models` | `errors` at most (pure) | network, Flet |
| `services` | models, utils, config | Flet UI |
| `presentation` | models, utils | network, Flet |
| `controllers` | services, models | Flet, `requests` |
| `theme`, `components` | presentation, models | network, app state |
| `dashboard` | everything above | `requests` |
| `main.py` | wires it all together | — |

How a search flows:
1. `WeatherDashboard` turns the click into `controller.search("London")`.
2. The controller runs the injected `WeatherService.fetch` in a worker thread, with
   race protection (only the newest request may update the screen).
3. `GeocodingService` resolves the name (cached); `HttpClient` sends the request
   (one quick retry for a dropped connection or a 5xx) and `parsers.py` builds a
   `WeatherData`. Every failure becomes a `WeatherError` with a friendly message.
4. The controller updates `AppState`; the dashboard calls `build_weather_view()` and
   copies the strings into the components. Air quality follows as a second,
   optional request; the last forecast is saved for an instant/offline next start.

### Units
Weather data stays in Open-Meteo's metric units (°C, km/h, mm, hPa, metres).
`UnitSettings` (one unit per measurement) is part of the app state; changing it only
re-formats the data already on screen. Conversions use exact definitions
(1 mi = 1.609344 km, 1 in = 25.4 mm, 1 m/s = 3.6 km/h, 1 inHg = 33.8638866667 hPa)
and one rounding rule, half away from zero on the decimal value (1.25 → 1.3).
Settings are saved as JSON under `unit_settings`; an older `units: "imperial"`
choice is migrated automatically.

### Charts
No chart library: the charts are drawn with `flet.canvas`, which ships with Flet
(Flet 1.x moved its chart controls to the separate `flet-charts` package; a canvas
needs no extra dependency and works the same on desktop and web). The work is split
so almost all of it is tested without drawing anything:
1. `presentation/charts.py` turns `WeatherData` + `UnitSettings` into a `ChartData`
   per chart. Hourly values come from the forecast's `hourly` block
   (`temperature_2m`, `apparent_temperature`, `precipitation_probability`,
   `wind_speed_10m`, `wind_gusts_10m`); the 5-day chart from `daily`. Each value is
   converted and rounded exactly like its label, so points, tooltips and data labels
   agree. Missing values stay `None` and become gaps.
2. `presentation/chart_geometry.py` maps those values to pixels. Each point owns
   one equal slot, so bars, line points, time labels and hover areas line up.
3. `components/weather_charts.py` draws the shapes and puts one invisible hover
   area (with the tooltip) over every slot. The dashboard redraws it when the
   forecast, units, theme or window width change; nothing is downloaded for that.

### Favourites and comparison
`WeatherCache` (services) wraps `WeatherService.fetch_for_place`: entries live
15 minutes, the 32 most recent places are kept, failures are never cached, and two
requests for the same place at once share one download. The main view's forecast is
added to it (`adopt`), so the city on screen never costs a second request.
`CityWeatherLoader` (controllers) loads many places at once (at most 4 in parallel)
and keeps a `CityWeather` per place: loading, ready, or error with any earlier data
kept. The favourite cards and the comparison both read from it, so one failing city
never blanks the others. The table's ▲/▼ marks and differences are computed from the
values as displayed, so two cities shown as "12.3 km/h" are never ranked apart.

### Location
**What works where.** Location uses Flet's official
[flet-geolocator](https://pypi.org/project/flet-geolocator/) service (the only
extra dependency). What the platform can do is read from Flet's page info at start,
never guessed:

| Where the app runs | Location | Notes |
|---|---|---|
| Web (`flet run --web`, any browser) | ✅ | The browser asks. Only on `https://` or `localhost`. Blocked? Allow it in the site settings. |
| Android / iOS (`flet build apk` / `ipa`) | ✅ | The permission is declared in `pyproject.toml` (approximate location only, while the app is open). |
| Windows / macOS desktop | ✅ | Uses the system's location service; macOS needs the entitlement in `pyproject.toml` when packaged. |
| Linux desktop | ❌ | Flet's location plugin has no Linux support. The button is hidden and Settings explains why; search for a city instead. |

**Flow.** The device is only ever asked when you press the button (never at start,
never by auto-refresh or auto-retry). The first time, a dialog explains why and what
happens to the location; the system's own prompt follows only if you continue. Then:
is location switched on? → permission (asked at most once per press, and *not at all*
if it was denied for good: the app points to the settings instead) → one position,
low accuracy, 15 s limit → rounded to 2 decimals (≈ 1 km) → place name from
OpenStreetMap's Nominatim → the forecast for those
coordinates. If no name is found the weather still loads, as "Current location".

**Errors**, each with its own message, the forecast on screen left as it was, and a
way out: permission denied (Retry asks again: you pressed it), blocked (Open settings
on phones and desktops, site settings in browsers), location services off (Open
settings), no position, timeout, unsupported device, and switched off in Settings.
Every message suggests searching for a city, and "Search instead" puts the cursor in
the search box.

**Privacy.** Precise coordinates are rounded the moment they arrive and are never
sent, stored or logged. The current location is kept in memory only: it is not added
to recents, not saved as the last city, and its forecast is not saved for offline
start (`tests/test_location.py` checks the stored preferences stay unchanged). Only
two booleans are stored: whether location is on, and whether you've seen the
explanation. Starring the current location is your choice, and stores only the rounded
spot. Settings → Location turns the whole feature off (the button disappears and
nothing is requested); turning it back on shows the explanation again.

Nominatim's usage policy asks for an identifying User-Agent: set `APP_USER_AGENT` in
`config.py` to your app's name and a contact before publishing.

### Air quality
**Source.** Open-Meteo's air-quality API (`air-quality-api.open-meteo.com`), which serves
the Copernicus CAMS forecasts: a 0.1° European model and a 0.4° global one, updated
hourly. One request per place, at the coordinates the search, a favourite or the
device location already resolved, asks for:

| Variables | Unit | Shown as |
|---|---|---|
| `us_aqi` | index, 0–500 | the headline number and category |
| `pm2_5`, `pm10`, `ozone`, `nitrogen_dioxide`, `carbon_monoxide`, `sulphur_dioxide` | µg/m³ | pollutant tiles |
| `us_aqi_<pollutant>` | index | each tile's own AQI and category |
| `grass_pollen`, `birch_pollen`, `alder_pollen`, `mugwort_pollen`, `olive_pollen`, `ragweed_pollen` | grains/m³ | pollen chips |
| hourly `us_aqi` | index | "Highest in the next 24 hours" |

**One standard.** Only the **US EPA AQI** is shown, labelled "US AQI · EPA" on the
section, the stats tile and in "About these measurements". The European AQI uses a
different scale (0–100+) and different category names, so it isn't requested or
shown. Categories are the EPA's: Good 0–50, Moderate 51–100, Unhealthy for
sensitive groups 101–150, Unhealthy 151–200, Very unhealthy 201–300, Hazardous
301–500. The overall AQI is the highest pollutant sub-index, and the section names
that pollutant. Sub-indices use the EPA averaging (PM 24 h, CO 8 h, O3 the higher
of 1 h/8 h, NO2 1 h, SO2 the higher of 1 h/24 h), which each tile's tooltip states.

**Units.** Concentrations are µg/m³ (micrograms per cubic metre), as Open-Meteo
returns them, whatever the weather units are set to; pollen is grains/m³. Values
under 100 show one decimal, larger ones whole numbers.

**Guidance** paraphrases the EPA category descriptions with "consider…" suggestions,
and every reading carries the note that it is general guidance, not medical advice.

**Missing data.** Every value is optional: null, negative, NaN or non-numeric values
become "—", missing pollutants are listed ("Not available here: NO2."), and a
response without a `current` block counts as a data error. Pollen is only
forecast for Europe in season; elsewhere the section says so instead of showing
zeros. If the request fails, the forecast is unaffected and the section says air
quality isn't available right now.

**Requests.** Answers are cached per place for 30 minutes (32 places, least recently
used dropped first); failures aren't cached. The weather appears first and the
air-quality section shows "Loading air quality…" until its answer arrives; on a
refresh the previous reading stays until the new one replaces it. The last
reading is saved with the forecast, so an offline start shows it too.

### Weather visuals
**Scenes follow the WMO weather code** (`presentation/weather_scene.py`):

| Codes | Scene |
|---|---|
| 0 / 1 | Clear: turning sun with a warm glow (1 adds a small cloud); at night a moon and twinkling stars |
| 2 | Partly cloudy: sun (or moon) behind two drifting clouds |
| 3 | Overcast: a muted grey card under a dense drift of cloud |
| 45, 48 | Fog: soft bands of mist drifting both ways |
| 51–57 | Drizzle: fine, slower, sparser drops |
| 61–67, 80–82 | Rain: drops get denser and faster from light to heavy/violent |
| 71–77, 85, 86 | Snow: two depths of falling flakes, denser when heavy (77 = light) |
| 95, 96, 99 | Thunderstorm: dark clouds, heavy rain and gentle lightning |
| unknown | nothing (no guessing) |

**Light by design.** Only plain Flet controls (no images, fonts or animation
libraries). Each moving layer is a strip of identical tiles that Flutter slides by
one tile with an implicit animation and then snaps back unseen, so the Python side
sends about two tiny messages per loop for the whole layer (under three a second for
a full scene; the server measured ~0–3 % CPU). Nothing runs while the window/tab is
hidden or when visuals are Still/Off. In a browser without a GPU (software
rendering) an animated scene costs about as much as two of Flutter's spinning
progress rings; on normal GPU-accelerated devices far less, and Still costs nothing.

**Readable and safe.** Effects sit behind the text at opacities chosen so that, with
every effect of a scene stacked at full strength on the frosted tiles, text still
meets WCAG AA (4.5:1) on every gradient in both themes (`tests/test_weather_scene.py`).
The dark-theme gradients were deepened slightly to make room. Lightning is a soft
brightening (≤ 8 % in the dark theme) that rises in 0.14 s and fades over 0.7 s, at
most once every 7–14 s: far from the three-flashes-a-second limit (WCAG 2.3.1).

**Your choice.** Settings → Weather visuals: *Animated*, *Still* (same scene, no
movement) or *Off* (plain gradient). If the device asks for reduced motion (Flet's
SemanticsService: "remove animations" on Android, "reduce motion" on iOS, the
browser's `prefers-reduced-motion`), the visuals stay still and the other small
animations (colour fades, the loading pulse) are switched off too.

### Testing without the network
Services take an `HttpClient`, which takes the HTTP function. Tests pass a fake:
```python
from fixtures import fake_http
with fake_http(side_effect=[geocode_response, forecast_response]) as (get, svc):
    data = svc.weather.fetch("Durban")
```
The controller and dashboard take plain callables (`fetch`, `fetch_air`,
`find_places`), so their tests use lambdas. `main.create_dashboard(page,
http_get=...)` builds the real wiring with any HTTP function.
