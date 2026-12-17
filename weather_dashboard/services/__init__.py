"""I/O: HTTP, Open-Meteo services, saved preferences and the saved forecast.

Every network service is a class taking an HttpClient, so tests inject a fake
HTTP function instead of patching `requests`.
"""
