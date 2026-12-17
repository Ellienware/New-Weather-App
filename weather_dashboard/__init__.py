"""Weather Dashboard: Open-Meteo services, app logic and a Flet UI.

Layers (each may import only from the ones above it; tests/test_architecture.py
checks this):

    config, errors                      constants and the user-facing error type
    utils                               weather codes, unit conversion, formatting
    models                              dataclasses
    services                            HTTP, geocoding, weather, air quality, storage
    presentation                        models -> display strings (view models)
    controllers                         app state and behaviour, no Flet
    theme, components                   Flet design tokens and widgets
    dashboard                           page layout + event wiring
    logging_config                      logging set-up (used by main.py)
"""
